"""Supabase Storage (bucket privado). Usa la clave de servicio: solo en el servidor."""
from urllib.parse import quote

import httpx

from core.config import Settings
from core.errors import AppError
from integrations.storage.base import SignedUpload


class SupabaseStorage:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None):
        if not settings.supabase_url or not settings.supabase_service_key:
            raise AppError(500, "storage_not_configured", "Supabase Storage no está configurado")
        self.base = settings.supabase_url.rstrip("/") + "/storage/v1"
        self.bucket = settings.storage_bucket
        self.ttl = settings.signed_url_ttl_s
        self.headers = {"Authorization": f"Bearer {settings.supabase_service_key}",
                        "apikey": settings.supabase_service_key}
        self.client = client or httpx.AsyncClient(timeout=30)

    def _obj(self, path: str) -> str:
        return f"{self.bucket}/{quote(path)}"

    async def create_signed_upload(self, path: str) -> SignedUpload:
        r = await self.client.post(f"{self.base}/object/upload/sign/{self._obj(path)}", headers=self.headers)
        if r.status_code >= 400:
            raise AppError(502, "storage_error", "No se pudo crear la URL de subida", {"status": r.status_code})
        body = r.json()
        url = body.get("url", "")
        full = url if url.startswith("http") else f"{self.base}{url}"
        return SignedUpload(path=path, url=full, token=body.get("token"), expires_in=7200)

    async def create_signed_download(self, path: str, expires_in: int | None = None) -> str:
        r = await self.client.post(f"{self.base}/object/sign/{self._obj(path)}", headers=self.headers,
                                   json={"expiresIn": expires_in or self.ttl})
        if r.status_code >= 400:
            raise AppError(502, "storage_error", "No se pudo firmar la descarga", {"status": r.status_code})
        signed = r.json().get("signedURL") or r.json().get("signedUrl", "")
        return signed if signed.startswith("http") else f"{self.base}{signed}"

    async def download(self, path: str) -> bytes:
        r = await self.client.get(f"{self.base}/object/{self._obj(path)}", headers=self.headers)
        if r.status_code >= 400:
            raise AppError(502, "storage_error", "No se pudo descargar el archivo", {"status": r.status_code})
        return r.content

    async def upload(self, path: str, data: bytes, content_type: str) -> None:
        # x-upsert=false: nunca sobrescribe (la foto original es inmutable)
        r = await self.client.post(f"{self.base}/object/{self._obj(path)}", content=data,
                                   headers={**self.headers, "Content-Type": content_type, "x-upsert": "false"})
        if r.status_code >= 400:
            raise AppError(502, "storage_error", "No se pudo subir el archivo", {"status": r.status_code})
