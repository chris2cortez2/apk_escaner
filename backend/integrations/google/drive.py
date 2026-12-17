"""Fotos originales en el Google Drive de la cuenta conectada por la organización.

- Alcance drive.file: la app solo ve los archivos y carpetas que ella misma crea.
- Carpetas: "<GOOGLE_DRIVE_FOLDER>/Fotos/AAAA-MM" (se crean una vez y se guardan en caché).
- Clave de almacenamiento: "gdrive:<id de la cuenta>:<id del archivo>".
- Los archivos nunca se sobrescriben: cada subida crea un archivo nuevo.
Documentación: https://developers.google.com/workspace/drive/api/guides/manage-uploads
"""
import json
import uuid
from datetime import date

import httpx

from core.config import get_settings
from core.crypto import decrypt
from core.errors import AppError
from integrations.google import oauth

FILES = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
FOLDER = "application/vnd.google-apps.folder"
PREFIX = "gdrive:"

def _client() -> httpx.AsyncClient:
    return oauth.http_client(60)


def is_drive_key(key: str) -> bool:
    return key.startswith(PREFIX)


def make_key(account_id, file_id: str) -> str:
    return f"{PREFIX}{account_id}:{file_id}"


def parse_key(key: str) -> tuple[str, str]:
    account_id, _, file_id = key[len(PREFIX):].partition(":")
    if not account_id or not file_id:
        raise AppError(400, "invalid_storage_key", "Clave de Drive inválida")
    return account_id, file_id


async def storage_account(conn, org_id) -> dict | None:
    cur = await conn.execute(
        "select id, email, refresh_token_enc, drive_folders from google_accounts "
        "where organization_id = %s and use_for_storage and status = 'connected'", (org_id,))
    return await cur.fetchone()


async def _token(account: dict) -> str:
    try:
        return await oauth.access_token(str(account["id"]), decrypt(account["refresh_token_enc"]),
                                        client=_client())
    except oauth.TokenRevoked as e:
        # Conexión aparte: el error de la solicitud deshace su transacción, pero esta marca debe quedar
        from core.db import open_pool
        async with (await open_pool()).connection() as c2:
            await c2.execute("update google_accounts set status = 'error' where id = %s", (account["id"],))
            await c2.commit()
        raise AppError(502, "google_reconnect_required",
                       "Google retiró el permiso de la cuenta; vuelve a conectarla en el panel") from e


async def _create_folder(http: httpx.AsyncClient, token: str, name: str, parent: str | None) -> str:
    body = {"name": name, "mimeType": FOLDER, **({"parents": [parent]} if parent else {})}
    r = await http.post(FILES, params={"fields": "id"}, json=body, headers={"Authorization": f"Bearer {token}"})
    if r.status_code >= 400:
        raise AppError(502, "drive_error", "No se pudo crear la carpeta en Drive", {"status": r.status_code})
    return r.json()["id"]


async def _folder_ok(http: httpx.AsyncClient, token: str, folder_id: str) -> bool:
    r = await http.get(f"{FILES}/{folder_id}", params={"fields": "id,trashed"},
                       headers={"Authorization": f"Bearer {token}"})
    return r.status_code == 200 and not r.json().get("trashed")


async def _month_folder(conn, http: httpx.AsyncClient, token: str, account: dict, today: date) -> str:
    folders = dict(account["drive_folders"] or {})
    month = f"{today:%Y-%m}"
    if folders.get(month) and await _folder_ok(http, token, folders[month]):
        return folders[month]
    root = folders.get("root")
    if not root or not await _folder_ok(http, token, root):
        root = await _create_folder(http, token, get_settings().google_drive_folder, None)
        photos = await _create_folder(http, token, "Fotos", root)
        folders = {"root": root, "photos": photos}
    folders[month] = await _create_folder(http, token, month, folders["photos"])
    await conn.execute("update google_accounts set drive_folders = %s where id = %s",
                       (json.dumps(folders), account["id"]))
    return folders[month]


async def upload(conn, account: dict, name: str, data: bytes, mime_type: str) -> str:
    """Sube un archivo nuevo y devuelve su clave gdrive:..."""
    token = await _token(account)
    async with _client() as http:
        parent = await _month_folder(conn, http, token, account, date.today())
        boundary = f"alby-{uuid.uuid4().hex}"
        meta = json.dumps({"name": name, "parents": [parent]}).encode()
        body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode() + meta +
                f"\r\n--{boundary}\r\nContent-Type: {mime_type}\r\n\r\n".encode() + data +
                f"\r\n--{boundary}--\r\n".encode())
        r = await http.post(UPLOAD, params={"uploadType": "multipart", "fields": "id"}, content=body,
                            headers={"Authorization": f"Bearer {token}",
                                     "Content-Type": f"multipart/related; boundary={boundary}"})
    if r.status_code >= 400:
        raise AppError(502, "drive_error", "No se pudo guardar la foto en Drive", {"status": r.status_code})
    return make_key(account["id"], r.json()["id"])


async def download(conn, key: str) -> bytes:
    account_id, file_id = parse_key(key)
    cur = await conn.execute("select id, refresh_token_enc from google_accounts where id = %s and status <> 'revoked'",
                             (account_id,))
    account = await cur.fetchone()
    if not account:
        raise AppError(404, "drive_account_missing", "La cuenta de Google de esta foto ya no está conectada")
    token = await _token(account)
    async with _client() as http:
        r = await http.get(f"{FILES}/{file_id}", params={"alt": "media"}, headers={"Authorization": f"Bearer {token}"})
    if r.status_code == 404:
        raise AppError(404, "drive_file_missing", "La foto ya no está en Drive")
    if r.status_code >= 400:
        raise AppError(502, "drive_error", "No se pudo leer la foto de Drive", {"status": r.status_code})
    return r.content
