"""Modelos de entrada/salida de la API."""
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

Mime = Literal["image/jpeg", "image/png", "image/webp"]


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=6, max_length=256)


class RefreshIn(BaseModel):
    refresh_token: str = Field(min_length=10, max_length=2048)


class UploadUrlIn(BaseModel):
    mime_type: Mime
    client_request_id: str = Field(min_length=8, max_length=128)


class UploadUrlOut(BaseModel):
    # direct: el teléfono sube al bucket con la URL firmada y luego llama a /documents/upload.
    # api: la organización guarda las fotos en Google Drive; el teléfono envía la foto a /documents/upload-file.
    mode: Literal["direct", "api"] = "direct"
    storage_key: str
    upload_url: str
    token: str | None
    expires_in: int


class DocumentIn(BaseModel):
    storage_key: str = Field(max_length=512)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    mime_type: Mime
    size_bytes: int = Field(gt=0)
    client_request_id: str = Field(min_length=8, max_length=128)
    captured_at: datetime | None = None
    template: str = "orden_proceso"


class DocumentOut(BaseModel):
    id: UUID
    status: str
    created: bool


class JobOut(BaseModel):
    id: UUID
    type: str
    status: str
    attempts: int
    last_error: str | None = None


class FieldUpdate(BaseModel):
    id: UUID
    action: Literal["verify", "correct", "illegible"]
    value: str | None = Field(default=None, max_length=500)
    unit: Literal["g_l", "percent"] | None = None


class FieldsUpdateIn(BaseModel):
    fields: list[FieldUpdate] = Field(min_length=1, max_length=500)


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    sort_order: int = 0


class ProductIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    kind: Literal["insumo", "articulo", "color"] = "insumo"
    category_id: UUID | None = None
    default_unit: Literal["g_l", "percent"] | None = None
    aliases: list[str] = Field(default_factory=list, max_length=50)
