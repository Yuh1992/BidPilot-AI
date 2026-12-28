"""Single-machine review pipeline. Do not hold transactions during inference."""

from threading import Lock
from typing import TypedDict
from uuid import UUID

from psycopg.types.json import Jsonb
from sqlalchemy import text

from app import bid_checks, db, retrieval, review_rules, scoring

RUN_LOCK = Lock()


class State(TypedDict, total=False):
    pid: UUID
    rid: UUID
    tender: list
    bids: list
    categories: list
    gaps: list
    checks: list
    baseline_id: UUID | None
    requirements_source_id: UUID | None


def params(s):
    return {"p": s["pid"], "r": s["rid"]}


def advance(conn, s, stage):
    if not conn.scalar(
        text("""
        UPDATE app.reviews SET stage=:stage,heartbeat_at=now()
        WHERE project_id=:p AND id=:r AND status='running' RETURNING id
    """),
        {**params(s), "stage": stage},
    ):
        raise RuntimeError("Inactive review")


def prepare(s: State):
    with db.engine().begin() as c:
        advance(c, s, "extract")
        blocks = (
            c.execute(
                text("""
          SELECT b.id,b.content,b.locator,b.version_id,b.embedding_model,d.kind,d.id AS document_id
          FROM app.review_inputs i
          JOIN app.blocks b ON b.version_id=i.version_id AND b.project_id=i.project_id
          JOIN app.documents d ON d.id=i.document_id
          WHERE i.review_id=:r AND i.project_id=:p ORDER BY d.id,b.ordinal
        """),
                params(s),
            )
            .mappings()
            .all()
        )
        tender = [b for b in blocks if b["kind"] == "tender"]
        bids = [b for b in blocks if b["kind"] != "tender"]
        if not tender or not bids:
            raise ValueError("EMPTY_INPUT")
    return {"tender": tender, "bids": bids}


def evidence(c, s, cid, side, block, quote, start=None):
    if start is None:
        start = block["content"].find(quote)
    end = start + len(quote)
    if start < 0 or block["content"][start:end] != quote or not quote:
        raise ValueError("BAD_QUOTE")
    if not c.scalar(
        text("""
        INSERT INTO app.evidence
            (project_id,check_id,block_id,side,start_offset,end_offset,quote)
        SELECT :p,:cid,b.id,:side,:start,:end,:quote FROM app.blocks b
        JOIN app.review_inputs i ON i.version_id=b.version_id AND i.project_id=b.project_id
        JOIN app.documents d ON d.id=i.document_id
        WHERE b.id=:bid AND i.review_id=:r AND i.project_id=:p
        AND ((d.kind='tender')=(:side='tender'))
        AND substring(b.content FROM :start+1 FOR :end-:start)=:quote
        RETURNING id
    """),
        {
            **params(s),
            "cid": cid,
            "bid": block["id"],
            "side": side,
            "start": start,
            "end": end,
            "quote": quote,
        },
    ):
        raise ValueError("Evidence outside selected inputs")


def comparison(previous, outcome):
    if previous is None:
        return None
    if previous == "incomplete" or outcome not in ("pass", "deviation"):
        return "pending"
    if previous == "pass":
        return "unchanged" if outcome == "pass" else "new"
    if outcome == "pass":
        return "resolved"
    return "persistent" if previous == "deviation" else "pending"


def requirements(c, s):
    if not s["baseline_id"]:
        yield from review_rules.extract_requirements(s["tender"], s["categories"])
        yield from scoring.requirements(s["tender"], s["categories"])
        return
    # The initial checklist and every subsequent set of placeholders are committed atomically.
    rows = (
        c.execute(
            text("""
        SELECT q.*,k.category,k.id AS previous_id,k.outcome AS previous
        FROM app.requirements q JOIN app.checks k
          ON k.requirement_id=q.id AND k.check_key=q.requirement_key
          AND k.project_id=q.project_id AND k.review_id=:base
        WHERE q.review_id=:source AND q.project_id=:p
    """),
            {**params(s), "base": s["baseline_id"], "source": s["requirements_source_id"]},
        )
        .mappings()
        .all()
    )
    if len(rows) != c.scalar(
        text(
            "SELECT count(*) FROM app.checks WHERE review_id=:base AND requirement_id IS NOT NULL"
        ),
        {"base": s["baseline_id"]},
    ):
        raise ValueError("Baseline mismatch")
    yield from rows


def independent_checks(c, s):
    if not bid_checks.CATEGORIES.intersection(s["categories"]):
        return
    previous = {}
    covered = set()
    if s["baseline_id"]:
        args = {**params(s), "base": s["baseline_id"]}
        previous = {
            row.check_key: row
            for row in c.execute(
                text("""
          SELECT id,check_key,category,outcome,retrieval_scope->>'subject' AS subject
          FROM app.checks WHERE review_id=:base AND project_id=:p AND requirement_id IS NULL
        """),
                args,
            )
        }
        covered = {
            str(i)
            for i in c.scalars(
                text("""
          SELECT i.document_id FROM app.review_inputs i JOIN app.reviews r ON r.id=i.review_id
          WHERE i.project_id=:p AND i.review_id=:base AND r.status='completed'
        """),
                args,
            )
        }
    yield from bid_checks.build(s, previous, covered)


def extract(s: State):
    checks = []
    sources = {b["id"]: b for b in s["tender"]}
    scope = {"version_ids": sorted({str(b["version_id"]) for b in s["bids"]})}
    with db.engine().begin() as c:
        for req in [*requirements(c, s), *independent_checks(c, s)]:
            args = {**params(s), **req}
            independent = req["category"] in bid_checks.CATEGORIES
            qid = (
                None
                if independent
                else req.get("id")
                or c.scalar(
                    text("""
              INSERT INTO app.requirements(project_id,review_id,requirement_key,source_block_id,
                quote_start,quote_end,subject,condition,operator,threshold,unit,mandatory,consequence)
              VALUES (:p,:r,:requirement_key,:source_block_id,:quote_start,:quote_end,:subject,
                :condition,:operator,:threshold,:unit,:mandatory,:consequence) RETURNING id
            """),
                    args,
                )
            )
            cid = c.scalar(
                text("""
              INSERT INTO app.checks(project_id,review_id,requirement_id,check_key,
                category,retrieval_scope,previous_check_id,change)
              VALUES (:p,:r,:qid,:requirement_key,:category,:scope,:prev,:change) RETURNING id
            """),
                {
                    **args,
                    "qid": qid,
                    "scope": Jsonb({**scope, "subject": req["subject"]} if independent else scope),
                    "prev": req.get("previous_id"),
                    "change": "pending" if s["baseline_id"] else None,
                },
            )
            if not independent:
                evidence(
                    c,
                    s,
                    cid,
                    "tender",
                    sources[req["source_block_id"]],
                    req["condition"],
                    req["quote_start"],
                )
            checks.append({**req, "id": cid})
        if not checks:
            raise ValueError("NO_REQUIREMENTS")
        advance(c, s, "retrieve")
    return {"checks": checks}


def save_result(s, req, answer):
    outcome = answer["outcome"]
    reason = answer["reason"]
    if outcome in ("pass", "deviation") and not answer["bids"]:
        outcome, reason = "needs_review", "缺少可核对的投标依据。"
    if s["gaps"] and (outcome != "deviation" or req["category"] in scoring.CATEGORIES):
        answer.pop("scoring", None)
        outcome = "incomplete"
        reason = "输入存在未解析范围，不能确认完整响应。"
    severity = {"deviation": "high" if req["mandatory"] else "medium", "no_evidence": "medium"}.get(
        outcome
    )
    suggestion = {
        "deviation": "核对条款前提与履约能力，修订不一致的响应。",
        "no_evidence": "补充证明或指出原文中的有效响应位置。",
        "needs_review": "请人工核对要求和原始分册。",
        "incomplete": "检查输入和本地模型后重试。",
    }
    if req["category"] in scoring.CATEGORIES:
        suggestion.update(
            deviation="核查重复记录，补充符合条件且有证明的不同合同。",
            needs_review="请按评分细则核实材料完整性与适用条件。",
        )
    if req["category"] == "text_quality":
        suggestion.update(deviation="请在原分册核对并修订文字，保留相关上下文。")
        if outcome == "deviation":
            severity = "low"
    elif req["category"] == "consistency":
        suggestion.update(deviation="逐册核对项目资料和承诺，统一口径后复核。")
    change = comparison(req.get("previous"), outcome)
    if req.get("initial_change"):
        change = req["initial_change"] if outcome == "deviation" else "pending"
    with db.engine().begin() as c:
        advance(c, s, "check")
        if "tender" in answer:
            evidence(c, s, req["id"], "tender", *answer["tender"])
        seen = set()
        for block, quote in answer["bids"]:
            key = (block["id"], quote)
            if key not in seen:
                evidence(c, s, req["id"], "bid", block, quote)
                seen.add(key)
        if outcome == "pass" and req.get("previous") == "deviation":
            # A favourable response elsewhere cannot prove the old conflicting passage was fixed.
            missing = c.scalar(
                text("""
              SELECT EXISTS(
                SELECT v.document_id FROM app.evidence e JOIN app.blocks b ON b.id=e.block_id
                JOIN app.document_versions v ON v.id=b.version_id
                WHERE e.project_id=:p AND e.check_id=:old AND e.side='bid'
                EXCEPT
                SELECT v.document_id FROM app.evidence e JOIN app.blocks b ON b.id=e.block_id
                JOIN app.document_versions v ON v.id=b.version_id
                WHERE e.project_id=:p AND e.check_id=:cid AND e.side='bid'
              )
            """),
                {**params(s), "old": req["previous_id"], "cid": req["id"]},
            )
            if missing:
                outcome = "needs_review"
                change = "pending"
                reason += "上一轮引用的分册缺少对应响应，请确认是否移除或遗漏。"
        c.execute(
            text("""
           UPDATE app.checks SET outcome=:outcome,reason=:reason,severity=:severity,
             scoring=:scoring,suggestion=:suggestion,change=:change
             WHERE project_id=:p AND review_id=:r AND id=:cid
        """),
            {
                **params(s),
                "cid": req["id"],
                "outcome": outcome,
                "reason": reason,
                "severity": severity,
                "suggestion": suggestion.get(outcome),
                "scoring": Jsonb(answer["scoring"]) if answer.get("scoring") else None,
                "change": change,
            },
        )


def audit(s: State):
    try:
        search = (
            retrieval.make_index(s["pid"], s["bids"])
            if any("answer" not in q for q in s["checks"])
            else None
        )
    except Exception as exc:
        raise ValueError("INDEX_FAILED") from exc
    with db.engine().begin() as c:
        advance(c, s, "check")
    for req in s["checks"]:
        try:
            if "answer" in req:
                answer = req["answer"]
            elif req["category"] in scoring.CATEGORIES:
                answer = scoring.judge(req, s["bids"], search)
            else:
                candidates = search(req["condition"])
                answer = review_rules.rule_judge(req, s["bids"])
                if answer is None:
                    answer = review_rules.semantic_judge(req, candidates)
        except Exception:
            answer = review_rules.result("incomplete", "检索或本地模型调用失败，请检查后重试。")
        save_result(s, req, answer)
    return {}


def finish(s: State):
    with db.engine().begin() as c:
        advance(c, s, "summarize")
        done, missing = c.execute(
            text("""
          SELECT count(*) FILTER(WHERE outcome<>'incomplete'),
            count(*) FILTER(WHERE outcome='incomplete')
          FROM app.checks WHERE project_id=:p AND review_id=:r
        """),
            params(s),
        ).one()
        status = "failed" if not done else "partial" if missing or s["gaps"] else "completed"
        c.execute(
            text("""
           UPDATE app.reviews SET status=:status,stage='done',finished_at=now(),error_code=:error
           WHERE id=:r AND project_id=:p
        """),
            {**params(s), "status": status, "error": "INCOMPLETE_CHECKS" if missing else None},
        )
    return {}


def run_review(pid, rid):
    with RUN_LOCK:
        with db.engine().begin() as c:
            task = (
                c.execute(
                    text("""
                UPDATE app.reviews SET status='running',started_at=now(),heartbeat_at=now()
                WHERE project_id=:p AND id=:r AND status='queued'
                RETURNING categories,gaps,baseline_id,requirements_source_id
            """),
                    {"p": pid, "r": rid},
                )
                .mappings()
                .first()
            )
        if not task:
            return
        try:
            from langgraph.graph import StateGraph

            graph = StateGraph(State)
            graph.add_sequence([prepare, extract, audit, finish])
            graph.set_entry_point("prepare")
            graph.set_finish_point("finish")
            from langsmith import tracing_context

            with tracing_context(enabled=False):
                graph.compile().invoke({"pid": pid, "rid": rid, **task})
        except Exception as exc:
            code = (
                str(exc)
                if str(exc) in ("NO_REQUIREMENTS", "EMPTY_INPUT", "INDEX_FAILED")
                else "REVIEW_ERROR"
            )
            with db.engine().begin() as c:
                c.execute(
                    text("""
                   UPDATE app.reviews SET status=CASE WHEN EXISTS(
                     SELECT 1 FROM app.checks WHERE review_id=:r AND outcome<>'incomplete'
                   ) THEN 'partial' ELSE 'failed' END,finished_at=now(),error_code=:code
                   WHERE project_id=:p AND id=:r AND status='running'
                """),
                    {"p": pid, "r": rid, "code": code},
                )
