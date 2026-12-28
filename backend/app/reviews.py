import json
from datetime import UTC, datetime
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from app import db, reporting, retrieval, review_rules, workflow
from app.documents import PageNo, Size, paginate, problem, project, required
from app.schemas import Page

BOOT_TIME = datetime.now(UTC)


def recover_interrupted(project_id: UUID):
    # Single-process development server: older jobs cannot still have a worker.
    # Do this only on review access, never on health checks or application import.
    with db.engine().begin() as c:
        c.execute(
            text("""
            UPDATE app.reviews r SET status=CASE WHEN EXISTS (
                SELECT 1 FROM app.checks k WHERE k.review_id=r.id AND k.outcome<>'incomplete'
            ) THEN 'partial' ELSE 'failed' END,
            finished_at=clock_timestamp(),error_code='INTERRUPTED'
            FROM app.projects p WHERE r.project_id=p.id AND p.id=:pid AND p.owner_id=:owner
              AND r.status IN ('queued','running') AND r.created_at < :boot
        """),
            {"pid": project_id, "owner": db.OWNER, "boot": BOOT_TIME},
        )


router = APIRouter(
    prefix="/api/projects/{project_id}/reviews",
    tags=["质检与复核"],
    dependencies=[Depends(recover_interrupted)],
)
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=120)]
OUTCOMES = ("pass", "deviation", "no_evidence", "needs_review", "incomplete")


class Recheck(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tender_version_id: UUID
    bid_version_ids: list[UUID] = Field(min_length=1)
    accept_partial: bool = False


class Selection(Recheck):
    categories: list[str] = Field(min_length=1)


class Opinion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["confirm", "false_positive", "request_evidence"]
    comment: str = Field(min_length=1, max_length=2000, pattern=r"^[^\x00]+$")
    expected_revision: int = Field(ge=0, strict=True)


class Decision(BaseModel):
    revision: int
    actor_id: str
    action: str
    comment: str
    created_at: datetime


class Review(BaseModel):
    id: UUID
    status: str
    stage: str
    mode: str
    retry_of_id: UUID | None
    baseline_id: UUID | None
    requirements_source_id: UUID | None
    changes: dict[str, int]
    tender_version_id: UUID
    bid_version_ids: list[UUID]
    categories: list[str]
    accept_partial: bool
    created_at: datetime
    finished_at: datetime | None
    error_code: str | None
    inputs: list[dict]
    gaps: list[dict]
    config: dict
    risk_counts: dict[str, int]
    category_counts: dict[str, dict[str, int]]
    outcomes: dict[str, int]
    total_checks: int | None
    processed_checks: int


class Requirement(BaseModel):
    id: UUID
    requirement_key: str
    source_block_id: UUID
    version_id: UUID
    locator: dict
    subject: str
    condition: str
    mandatory: bool
    operator: str | None
    threshold: float | None
    unit: str | None
    consequence: str | None
    quote_start: int
    quote_end: int


class Scoring(BaseModel):
    observed: int | None = None
    target: int | None = None
    gap: int | None = None
    duplicates: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)


class Check(BaseModel):
    scoring: Scoring | None
    id: UUID
    review_id: UUID
    requirement_id: UUID | None
    subject: str
    category: str
    outcome: str
    severity: str | None
    reason: str
    suggestion: str | None
    retrieval_scope: dict
    previous_check_id: UUID | None
    change: str | None


class Detail(Check):
    evidence: list[dict]
    decisions: list[Decision]


def read_review(c, pid, rid):
    args = {"p": pid, "r": rid}
    task = required(
        c.execute(
            text("""
       SELECT id,status,stage,mode,retry_of_id,baseline_id,requirements_source_id,
          categories,accept_partial,
          created_at,finished_at,error_code,gaps,config FROM app.reviews
       WHERE project_id=:p AND id=:r"""),
            args,
        )
        .mappings()
        .first()
    )
    inputs = (
        c.execute(
            text("""
        SELECT d.id AS document_id,d.label,d.kind,v.id AS version_id,v.version_no,v.original_name
        FROM app.review_inputs i JOIN app.documents d ON i.document_id=d.id
        JOIN app.document_versions v ON i.version_id=v.id
        WHERE i.project_id=:p AND i.review_id=:r ORDER BY d.kind,d.id
    """),
            args,
        )
        .mappings()
        .all()
    )
    counts = dict.fromkeys(OUTCOMES, 0)
    changes = dict.fromkeys(("resolved", "persistent", "pending", "new", "unchanged"), 0)
    risks = dict.fromkeys(reporting.RISKS, 0)
    categories = {k: dict.fromkeys(OUTCOMES, 0) for k in reporting.CATEGORIES}
    for key, change, category, severity, n in c.execute(
        text("""
       SELECT outcome,change,category,severity,count(*) FROM app.checks
       WHERE project_id=:p AND review_id=:r GROUP BY outcome,change,category,severity"""),
        args,
    ):
        counts[key] += n
        categories[category][key] += n
        if severity in risks:
            risks[severity] += n
        if change:
            changes[change] += n
    total = sum(counts.values())
    return Review(
        **task,
        inputs=inputs,
        outcomes=counts,
        risk_counts=risks,
        category_counts=categories,
        changes=changes,
        total_checks=total or None,
        processed_checks=total - counts["incomplete"],
        tender_version_id=next(x.version_id for x in inputs if x.kind == "tender"),
        bid_version_ids=[x.version_id for x in inputs if x.kind != "tender"],
    )


def enqueue(pid, body, key, response, tasks, retry=None, baseline=None):
    with db.engine().begin() as c:
        project(c, pid)
        c.execute(text("SELECT id FROM app.projects WHERE id=:p FOR UPDATE"), {"p": pid})
        if retry:
            old = read_review(c, pid, retry)
            if old.status not in ("partial", "failed"):
                raise problem("NOT_RETRYABLE", "仅未完成或失败任务可重试", 409)
            body = Selection.model_validate(old.model_dump(include=set(Selection.model_fields)))
            baseline = old.baseline_id
        source = None
        if baseline:
            base = read_review(c, pid, baseline)
            if (
                base.status not in ("completed", "partial")
                or not base.total_checks
                or base.tender_version_id != body.tender_version_id
            ):
                raise problem(
                    "BASELINE_MISMATCH", "请使用已生成报告的基线及相同招标版本，或新建首审", 409
                )
            source = base.requirements_source_id or baseline
            body = Selection(**body.model_dump(exclude={"categories"}), categories=base.categories)
        categories = sorted(set(body.categories))
        if set(categories) - set(reporting.CATEGORIES):
            raise problem("UNSUPPORTED_CATEGORY", "包含暂不支持的检查类别", 422)
        ids = [body.tender_version_id, *sorted(body.bid_version_ids)]
        digest = sha256(
            json.dumps(
                [str(retry), list(map(str, ids)), categories, body.accept_partial]
                + ([str(baseline)] if baseline else [])
            ).encode()
        ).hexdigest()
        previous = c.execute(
            text("""
            SELECT id,request_hash FROM app.reviews WHERE project_id=:p AND request_key=:k
        """),
            {"p": pid, "k": key},
        ).first()
        if previous:
            if previous.request_hash != digest:
                raise problem("IDEMPOTENCY_CONFLICT", "请求键已用于另一组输入", 409)
            response.status_code = 200
            return read_review(c, pid, previous.id)
        rows = (
            c.execute(
                text("""
            SELECT v.id,v.document_id,d.kind,v.parse_status,v.gaps
            FROM app.document_versions v JOIN app.documents d ON v.document_id=d.id
            WHERE v.project_id=:p AND v.id=ANY(:ids) FOR SHARE
        """),
                {"p": pid, "ids": ids},
            )
            .mappings()
            .all()
        )
        if len(rows) != len(set(ids)):
            raise problem("NOT_FOUND", "未找到指定版本")
        if len({row.document_id for row in rows}) != len(ids):
            raise problem("DUPLICATE_DOCUMENT", "每一册只能选择一个版本", 422)
        gaps = []
        for row in rows:
            if (row.kind == "tender") != (row.id == ids[0]):
                raise problem("INVALID_INPUT", "须选择一份招标文件及投标分册", 422)
            if row.parse_status != "ready" and not (
                body.accept_partial and row.parse_status == "partial"
            ):
                raise problem("INPUT_NOT_READY", "文件无法使用或未确认部分解析", 409)
            gaps.extend({**gap, "version_id": str(row.id)} for gap in row.gaps)
        config = {
            "embedding": retrieval.MODEL,
            "reranker": retrieval.RERANK,
            "llm": review_rules.QWEN,
            "pipeline": "m04.1" if {"visibility", "top_score"}.intersection(categories) else "p0.1",
            "rrf_k": 60,
            "top_k": 5,
        }
        if {"consistency", "text_quality"}.intersection(categories):
            config["pipeline"] = "m05.1"
        if retry and old.config != config:
            raise problem("CONFIG_CHANGED", "模型配置已改变，请新建质检", 409)
        rid = c.scalar(
            text("""
          INSERT INTO app.reviews(project_id,request_key,request_hash,categories,accept_partial,
            config,gaps,retry_of_id,mode,baseline_id,requirements_source_id,created_at)
            VALUES (:p,:key,:digest,:categories,:accept,:config,:gaps,:retry,:mode,:base,:source,
                    clock_timestamp())
          RETURNING id"""),
            {
                "p": pid,
                "key": key,
                "digest": digest,
                "categories": categories,
                "accept": body.accept_partial,
                "config": Jsonb(config),
                "gaps": Jsonb(gaps),
                "retry": retry,
                "mode": "recheck" if baseline else "initial",
                "base": baseline,
                "source": source,
            },
        )
        c.execute(
            text("""
            INSERT INTO app.review_inputs(project_id,review_id,document_id,version_id)
            VALUES (:p,:r,:d,:v)
        """),
            [{"p": pid, "r": rid, "d": row.document_id, "v": row.id} for row in rows],
        )
        c.execute(text("UPDATE app.projects SET updated_at=now() WHERE id=:p"), {"p": pid})
        task = read_review(c, pid, rid)
    tasks.add_task(workflow.run_review, pid, rid)
    return task


@router.post("", status_code=202)
def start(
    project_id: UUID, body: Selection, key: Key, response: Response, tasks: BackgroundTasks
) -> Review:
    return enqueue(project_id, body, key, response, tasks)


@router.post("/{review_id}/rechecks", status_code=202)
def recheck(
    project_id: UUID,
    review_id: UUID,
    body: Recheck,
    key: Key,
    response: Response,
    tasks: BackgroundTasks,
) -> Review:
    return enqueue(project_id, body, key, response, tasks, baseline=review_id)


@router.post("/{review_id}/retry", status_code=202)
def retry(
    project_id: UUID, review_id: UUID, key: Key, response: Response, tasks: BackgroundTasks
) -> Review:
    return enqueue(project_id, None, key, response, tasks, retry=review_id)


@router.get("")
def history(project_id: UUID, page: PageNo = 1, page_size: Size = 20) -> Page[Review]:
    with db.engine().connect() as c:
        project(c, project_id)
        result = paginate(
            c,
            "SELECT id FROM app.reviews WHERE project_id=:p",
            {"p": project_id},
            "created_at DESC,id DESC",
            page,
            page_size,
        )
        result["items"] = [read_review(c, project_id, r["id"]) for r in result["items"]]
        return result


@router.get("/{review_id}")
def state(project_id: UUID, review_id: UUID) -> Review:
    with db.engine().connect() as c:
        project(c, project_id)
        return read_review(c, project_id, review_id)


@router.get("/{review_id}/report")
def report(project_id: UUID, review_id: UUID) -> Review:
    task = state(project_id, review_id)
    if task.status not in ("completed", "partial"):
        raise problem("REPORT_NOT_READY", "目前没有可用报告", 409)
    return task


@router.get("/{review_id}/report/export", response_class=Response)
def export(project_id: UUID, review_id: UUID, format: Literal["html", "csv"] = "html") -> Response:
    task = report(project_id, review_id)
    with db.engine().connect() as c:
        name = project(c, project_id).name
        baseline = read_review(c, project_id, task.baseline_id) if task.baseline_id else None
        content = reporting.render(c, project_id, name, task, baseline, format)
    return Response(
        content,
        media_type=f"text/{format}",
        headers={
            "Content-Disposition": f'attachment; filename="BidPilot-{review_id}.{format}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/{review_id}/requirements")
def requirements(
    project_id: UUID, review_id: UUID, page: PageNo = 1, page_size: Size = 20
) -> Page[Requirement]:
    with db.engine().connect() as c:
        project(c, project_id)
        task = read_review(c, project_id, review_id)
        return paginate(
            c,
            """
          SELECT q.*,b.version_id,b.locator,b.ordinal FROM app.requirements q
          JOIN app.blocks b ON q.source_block_id=b.id WHERE q.project_id=:p AND q.review_id=:r
        """,
            {"p": project_id, "r": task.requirements_source_id or review_id},
            "ordinal,quote_start",
            page,
            page_size,
        )


CHECKS = """
   SELECT k.*,coalesce(q.subject,k.retrieval_scope->>'subject') AS subject,
     b.ordinal,q.quote_start FROM app.checks k
   LEFT JOIN app.requirements q ON q.id=k.requirement_id
   LEFT JOIN app.blocks b ON b.id=q.source_block_id
   WHERE k.project_id=:p AND k.review_id=:r
"""


@router.get("/{review_id}/checks")
def checks(
    project_id: UUID,
    review_id: UUID,
    page: PageNo = 1,
    page_size: Size = 20,
    category: str | None = None,
    outcome: str | None = None,
    severity: str | None = None,
    change: Literal["resolved", "persistent", "pending", "new", "unchanged"] | None = None,
) -> Page[Check]:
    with db.engine().connect() as c:
        project(c, project_id)
        read_review(c, project_id, review_id)
        query = CHECKS
        args = {"p": project_id, "r": review_id}
        for field, value in [
            ("category", category),
            ("outcome", outcome),
            ("severity", severity),
            ("change", change),
        ]:
            if value:
                query += f" AND k.{field}=:{field}"
                args[field] = value
        return paginate(c, query, args, "ordinal,quote_start,check_key", page, page_size)


@router.get("/{review_id}/checks/{check_id}")
def detail(project_id: UUID, review_id: UUID, check_id: UUID) -> Detail:
    with db.engine().connect() as c:
        project(c, project_id)
        args = {"p": project_id, "r": review_id, "k": check_id}
        item = required(c.execute(text(CHECKS + " AND k.id=:k"), args).mappings().first())
        rows = (
            c.execute(
                text("""
            SELECT e.side,e.block_id,e.quote,e.start_offset,e.end_offset,b.locator,b.version_id,
            v.original_name,v.version_no,d.label
            FROM app.evidence e JOIN app.blocks b ON b.id=e.block_id
            JOIN app.review_inputs i ON i.version_id=b.version_id AND i.review_id=:r
            JOIN app.document_versions v ON v.id=b.version_id
            JOIN app.documents d ON d.id=v.document_id
            WHERE e.check_id=:k AND e.project_id=:p ORDER BY e.side DESC,d.label,b.ordinal
        """),
                args,
            )
            .mappings()
            .all()
        )
        decisions = (
            c.execute(
                text("""SELECT revision,action,actor_id,comment,created_at
          FROM app.decisions WHERE project_id=:p AND check_id=:k ORDER BY revision"""),
                args,
            )
            .mappings()
            .all()
        )
        return Detail(**item, evidence=rows, decisions=decisions)


@router.post("/{review_id}/checks/{check_id}/decisions", status_code=201)
def decide(project_id: UUID, review_id: UUID, check_id: UUID, body: Opinion) -> Decision:
    with db.engine().begin() as c:
        project(c, project_id)
        args = {"p": project_id, "r": review_id, "k": check_id}
        status = required(
            c.execute(
                text("""
          SELECT r.status FROM app.checks k JOIN app.reviews r ON r.id=k.review_id
          WHERE k.project_id=:p AND k.review_id=:r AND k.id=:k FOR UPDATE OF k
        """),
                args,
            ).first()
        ).status
        if status not in ("completed", "partial"):
            raise problem("REPORT_NOT_READY", "请在报告生成后提交意见", 409)
        revision = c.scalar(
            text("SELECT coalesce(max(revision),0) FROM app.decisions WHERE check_id=:k"), args
        )
        if revision != body.expected_revision:
            raise problem("REVISION_CONFLICT", "意见已更新，请刷新记录后重新核对", 409)
        row = (
            c.execute(
                text("""
          INSERT INTO app.decisions(project_id,check_id,actor_id,revision,action,comment)
          VALUES (:p,:k,:actor,:revision,:action,:comment)
          RETURNING revision,actor_id,action,comment,created_at
        """),
                {
                    **args,
                    "actor": db.OWNER,
                    "revision": revision + 1,
                    "action": body.action,
                    "comment": body.comment,
                },
            )
            .mappings()
            .one()
        )
        return Decision(**row)
