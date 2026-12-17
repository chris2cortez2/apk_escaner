"""Almacenamiento en memoria para pruebas y desarrollo sin Supabase."""
from integrations.storage.base import SignedUpload


class MemoryStorage:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    async def create_signed_upload(self, path: str) -> SignedUpload:
        return SignedUpload(path=path, url=f"memory://upload/{path}", token="test", expires_in=7200)

    async def create_signed_download(self, path: str, expires_in: int | None = None) -> str:
        return f"memory://download/{path}?ttl={expires_in or 600}"

    async def download(self, path: str) -> bytes:
        return self.objects[path]

    async def upload(self, path: str, data: bytes, content_type: str) -> None:
        if path in self.objects:
            raise FileExistsError(path)
        self.objects[path] = data
