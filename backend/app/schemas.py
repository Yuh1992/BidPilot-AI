from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

Kind = Literal["tender", "commercial", "technical", "attachment"]
ParseStatus = Literal["parsing", "ready", "partial", "failed"]


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class Project(BaseModel):
    id: UUID
    name: str
    created_at: datetime
    updated_at: datetime
    latest_review: dict | None = None


class Page[T](BaseModel):
    items: list[T]
    page: int
    page_size: int
    total: int


class Upload(BaseModel):
    document_id: UUID
    version_id: UUID
    version_no: int
    parse_status: ParseStatus


class Version(Upload):
    original_name: str
    byte_size: int
    media_type: str
    created_at: datetime
    parsed_at: datetime | None
    gaps: list[dict]
    block_count: int


class Document(BaseModel):
    id: UUID
    label: str
    kind: Kind
    versions: list[Version]


class Block(BaseModel):
    id: UUID
    version_id: UUID
    ordinal: int
    content: str
    locator: dict
