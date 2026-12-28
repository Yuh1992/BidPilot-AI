from hashlib import sha256
from pathlib import Path
from threading import Lock
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
)
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from sqlalchemy import text

from app import db
from app.parsing import MIME, PARSER_VERSION, extract, validate
from app.schemas import Block, Document, Kind, Page, Project, ProjectCreate, Upload

router = APIRouter(prefix="/api/projects", tags=["M01"])
PageNo = Annotated[int, Query(ge=1)]
Size = Annotated[int, Query(ge=1, le=100)]
MAX_SIZE = 50 * 1024 * 1024
_PARSE_LOCK = Lock()


def problem(code, message, status=404):
    return HTTPException(status, {"code": code, "message": message})


def required(row):
    if row is None:
        raise problem("NOT_FOUND", "未找到该资源")
    return row


PROJECTS = """
SELECT id,name,created_at,updated_at,
(SELECT jsonb_build_object('id',r.id,'status',r.status) FROM app.reviews r
 WHERE r.project_id=projects.id ORDER BY r.created_at DESC LIMIT 1) AS latest_review
FROM app.projects
"""


def project(conn, pid):
    return required(
        conn.execute(
            text(PROJECTS + " WHERE id=:p AND owner_id=:owner"),
            {"p": pid, "owner": db.OWNER},
        )
        .mappings()
        .first()
    )


def paginate(conn, query, args, order, page, size):
    total = conn.scalar(text(f"SELECT count(*) FROM ({query}) AS matched"), args)
    rows = conn.execute(
        text(f"{query} ORDER BY {order} LIMIT :limit OFFSET :offset"),
        {**args, "limit": size, "offset": (page - 1) * size},
    ).mappings()
    return {"items": [dict(r) for r in rows], "total": total, "page": page, "page_size": size}


@router.post("", status_code=201)
def create_project(body: ProjectCreate) -> Project:
    with db.engine().begin() as conn:
        pid = conn.scalar(
            text("""
        INSERT INTO app.projects(owner_id,name) VALUES (:owner,:name) RETURNING id"""),
            {"owner": db.OWNER, "name": body.name},
        )
        return Project(**project(conn, pid))


@router.get("")
def projects(page: PageNo = 1, page_size: Size = 20) -> Page[Project]:
    with db.engine().connect() as conn:
        return paginate(
            conn,
            PROJECTS + " WHERE owner_id=:owner",
            {"owner": db.OWNER},
            "updated_at DESC,id",
            page,
            page_size,
        )


@router.get("/{project_id}")
def detail(project_id: UUID) -> Project:
    with db.engine().connect() as conn:
        return Project(**project(conn, project_id))


@router.get("/{project_id}/documents")
def documents(project_id: UUID, page: PageNo = 1, page_size: Size = 20) -> Page[Document]:
    with db.engine().connect() as conn:
        project(conn, project_id)
        result = paginate(
            conn,
            "SELECT id,kind,label FROM app.documents WHERE project_id=:p",
            {"p": project_id},
            "CASE kind WHEN 'tender' THEN 1 WHEN 'commercial' THEN 2 "
            "WHEN 'technical' THEN 3 ELSE 4 END,created_at,id",
            page,
            page_size,
        )
        by_id = {doc["id"]: doc for doc in result["items"]}
        if not by_id:
            return result
        for doc in by_id.values():
            doc["versions"] = []
        versions = conn.execute(
            text("""
            SELECT v.id AS version_id,document_id,version_no,parse_status,original_name,
            byte_size,media_type,created_at,parsed_at,gaps,
            (SELECT count(*) FROM app.blocks b WHERE b.version_id=v.id) AS block_count
            FROM app.document_versions v WHERE project_id=:p AND document_id=ANY(:ids)
            ORDER BY version_no DESC"""),
            {"p": project_id, "ids": list(by_id)},
        ).mappings()
        for row in versions:
            by_id[row["document_id"]]["versions"].append(row)
        return result


def publish(pid, vid, path):
    # Serialize extraction locally. A repeated upload can resume an interrupted parse.
    with _PARSE_LOCK:
        with db.engine().connect() as conn:
            if not conn.scalar(
                text("""
                SELECT id FROM app.document_versions
                WHERE project_id=:p AND id=:v AND parse_status='parsing'
            """),
                {"p": pid, "v": vid},
            ):
                return
        _parse_and_publish(pid, vid, path)


def _parse_and_publish(pid, vid, path):
    args = {"p": pid, "v": vid}
    try:
        blocks, gaps = extract(path)
        status = "failed" if not blocks else "partial" if gaps else "ready"
        with db.engine().begin() as conn:
            if not conn.scalar(
                text("""
                SELECT id FROM app.document_versions
                WHERE project_id=:p AND id=:v AND parse_status='parsing' FOR UPDATE
            """),
                args,
            ):
                return
            for start in range(0, len(blocks), 500):
                conn.execute(
                    text("""
                    INSERT INTO app.blocks(project_id,version_id,ordinal,content,locator)
                    VALUES (:p,:v,:ordinal,:content,:locator)
                """),
                    [
                        {**args, **b, "locator": Jsonb(b["locator"])}
                        for b in blocks[start : start + 500]
                    ],
                )
            conn.execute(
                text("""
                UPDATE app.document_versions SET parse_status=:s,parsed_at=now(),gaps=:g
                WHERE id=:v AND project_id=:p"""),
                {**args, "s": status, "g": Jsonb(gaps)},
            )
    except Exception:
        with db.engine().begin() as conn:
            conn.execute(
                text("""
                UPDATE app.document_versions SET parse_status='failed',parsed_at=now(),gaps=:g
                WHERE id=:v AND project_id=:p AND parse_status='parsing'"""),
                {**args, "g": Jsonb([{"reason": "解析失败，请检查文件是否损坏或加密"}])},
            )


def save_version(pid, file, tasks, response, *, kind=None, label=None, did=None):
    name = (file.filename or "").replace("\\", "/").split("/")[-1]
    ext = Path(name).suffix.lower()
    if ext not in MIME or len(name) > 255 or any(ord(c) < 32 for c in name):
        raise problem("UNSUPPORTED_FORMAT", "请选择有效的 PDF 或 DOCX 文件", 415)
    if file.size and file.size > MAX_SIZE:
        raise problem("FILE_TOO_LARGE", "单文件最多 50 MiB", 413)
    with db.engine().connect() as conn:
        project(conn, pid)
    db.STORAGE.mkdir(parents=True, exist_ok=True)
    vid = uuid4()
    path = db.STORAGE / f"{vid}{ext}"
    digest = sha256()
    size = 0
    keep = False
    try:
        with path.open("xb") as out:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_SIZE:
                    raise problem("FILE_TOO_LARGE", "单文件最多 50 MiB", 413)
                out.write(chunk)
                digest.update(chunk)
        try:
            validate(path, ext)
        except ValueError as exc:
            raise problem("UNSUPPORTED_FORMAT", "文件内容与扩展名不匹配或包结构无效", 415) from exc
        with db.engine().begin() as conn:
            project(conn, pid)
            if did is None:
                did = conn.scalar(
                    text("""
                    INSERT INTO app.documents(project_id,kind,label) VALUES (:p,:k,:l)
                    ON CONFLICT (project_id,kind,label) DO NOTHING RETURNING id
                """),
                    {"p": pid, "k": kind, "l": label},
                )
                if not did:
                    raise problem("DUPLICATE_DOCUMENT", "同名分册已存在，请在原分册上传新版本", 409)
            args = {"d": did, "p": pid, "sha": digest.hexdigest()}
            required(
                conn.scalar(
                    text("""
                SELECT id FROM app.documents WHERE id=:d AND project_id=:p FOR UPDATE"""),
                    args,
                )
            )
            duplicate = (
                conn.execute(
                    text("""
                SELECT id AS version_id,document_id,version_no,parse_status,storage_key
                FROM app.document_versions WHERE document_id=:d AND project_id=:p AND sha256=:sha
                AND parse_status IN ('ready','partial','parsing') ORDER BY version_no DESC LIMIT 1
            """),
                    args,
                )
                .mappings()
                .first()
            )
            if duplicate:
                if duplicate["parse_status"] == "parsing":
                    tasks.add_task(
                        publish, pid, duplicate["version_id"], db.STORAGE / duplicate["storage_key"]
                    )
                response.status_code = 200
                return Upload(**duplicate)
            number = conn.scalar(
                text("""
                INSERT INTO app.document_versions
                (id,project_id,document_id,version_no,original_name,storage_key,sha256,
                 byte_size,media_type,parser_version)
                SELECT :v,:p,:d,COALESCE(MAX(version_no),0)+1,:name,:key,:sha,:size,:mime,:parser
                FROM app.document_versions WHERE document_id=:d AND project_id=:p
                RETURNING version_no"""),
                {
                    **args,
                    "v": vid,
                    "name": name,
                    "key": path.name,
                    "size": size,
                    "mime": MIME[ext],
                    "parser": PARSER_VERSION,
                },
            )
            conn.execute(
                text("UPDATE app.projects SET updated_at=clock_timestamp() WHERE id=:p"), args
            )
        keep = True
        tasks.add_task(publish, pid, vid, path)
        return Upload(document_id=did, version_id=vid, version_no=number, parse_status="parsing")
    finally:
        if not keep:
            path.unlink(missing_ok=True)


@router.post("/{project_id}/documents", status_code=202)
def upload(
    project_id: UUID,
    tasks: BackgroundTasks,
    response: Response,
    kind: Annotated[Kind, Form()],
    label: Annotated[str, Form(max_length=100)],
    file: Annotated[UploadFile, File()],
) -> Upload:
    if not label.strip() or "\x00" in label:
        raise problem("INVALID_INPUT", "请填写分册名称", 422)
    return save_version(project_id, file, tasks, response, kind=kind, label=label.strip())


@router.post("/{project_id}/documents/{document_id}/versions", status_code=202)
def revise(
    project_id: UUID,
    document_id: UUID,
    tasks: BackgroundTasks,
    response: Response,
    file: Annotated[UploadFile, File()],
) -> Upload:
    return save_version(project_id, file, tasks, response, did=document_id)


def version(conn, pid, vid):
    project(conn, pid)
    return required(
        conn.execute(
            text("""
        SELECT original_name,storage_key,media_type FROM app.document_versions
        WHERE project_id=:p AND id=:v"""),
            {"p": pid, "v": vid},
        )
        .mappings()
        .first()
    )


@router.get("/{project_id}/versions/{version_id}/blocks")
def blocks(
    project_id: UUID,
    version_id: UUID,
    page: PageNo = 1,
    page_size: Size = 20,
    block_id: UUID | None = None,
) -> Page[Block]:
    with db.engine().connect() as conn:
        version(conn, project_id, version_id)
        query = """SELECT id,version_id,ordinal,content,locator FROM app.blocks
            WHERE version_id=:v AND project_id=:p"""
        if block_id:
            query += " AND id=:b"
        return paginate(
            conn,
            query,
            {"p": project_id, "v": version_id, "b": block_id},
            "ordinal",
            page,
            page_size,
        )


@router.get("/{project_id}/versions/{version_id}/file")
def download(project_id: UUID, version_id: UUID) -> FileResponse:
    with db.engine().connect() as conn:
        row = version(conn, project_id, version_id)
    path = (db.STORAGE / row["storage_key"]).resolve()
    if path.parent != db.STORAGE.resolve() or not path.is_file():
        raise problem("NOT_FOUND", "原始文件不可用")
    return FileResponse(
        path,
        filename=row["original_name"],
        media_type=row["media_type"],
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
