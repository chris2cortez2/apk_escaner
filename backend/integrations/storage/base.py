"""Interfaz de almacenamiento: permite cambiar Supabase Storage por R2/S3 sin tocar la API."""
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class SignedUpload:
    path: str
    url: str
    token: str | None
    expires_in: int


class StorageBackend(Protocol):
    async def create_signed_upload(self, path: str) -> SignedUpload: ...
    async def create_signed_download(self, path: str, expires_in: int) -> str: ...
    async def download(self, path: str) -> bytes: ...
    async def upload(self, path: str, data: bytes, content_type: str) -> None: ...
