"""Enruta por clave: "gdrive:..." va a Google Drive; el resto, al almacenamiento base (Supabase/memoria).

Las fotos de Drive se muestran con un enlace temporal firmado hacia la API (/api/v1/files/...),
porque el token de Google nunca sale del servidor.
"""
import time
from urllib.parse import quote

from core.config import get_settings
from core.crypto import sign_value
from integrations.google import drive
from integrations.storage.base import SignedUpload, StorageBackend


def signed_file_url(key: str, expires_in: int | None = None) -> str:
    s = get_settings()
    exp = int(time.time()) + (expires_in or s.file_url_ttl_s)
    base = s.public_api_url.rstrip("/")
    return f"{base}/api/v1/files/{quote(key, safe='')}?e={exp}&s={sign_value(key, exp)}"


class RoutedStorage:
    def __init__(self, base: StorageBackend):
        self.base = base

    async def create_signed_upload(self, path: str) -> SignedUpload:
        return await self.base.create_signed_upload(path)

    async def create_signed_download(self, path: str, expires_in: int | None = None) -> str:
        if drive.is_drive_key(path):
            return signed_file_url(path, expires_in)
        return await self.base.create_signed_download(path, expires_in)

    async def download(self, path: str) -> bytes:
        if drive.is_drive_key(path):
            from core.db import open_pool
            async with (await open_pool()).connection() as conn:
                return await drive.download(conn, path)
        return await self.base.download(path)

    async def upload(self, path: str, data: bytes, content_type: str) -> None:
        await self.base.upload(path, data, content_type)
