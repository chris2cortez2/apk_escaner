"""Entrega fotos guardadas en Google Drive mediante enlaces temporales firmados.

Una etiqueta <img> no puede enviar el token de la app; por eso el enlace lleva una firma HMAC con
vencimiento (ver integrations/storage/routed.py). El token de Google nunca sale del servidor.
"""
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from core.crypto import check_signature
from core.db import get_conn
from core.errors import AppError
from integrations.google import drive

router = APIRouter(prefix="/files", tags=["archivos"])


@router.get("/{key}")
async def get_file(key: str, e: int = Query(...), s: str = Query(..., max_length=64), conn=Depends(get_conn)):
    if not drive.is_drive_key(key) or not check_signature(key, e, s):
        raise AppError(403, "invalid_link", "El enlace no es válido o venció")
    cur = await conn.execute("select mime_type from documents where storage_original_key = %s limit 1", (key,))
    row = await cur.fetchone()
    data = await drive.download(conn, key)
    return Response(content=data, media_type=(row or {}).get("mime_type") or "image/jpeg",
                    headers={"Cache-Control": "private, max-age=600", "X-Content-Type-Options": "nosniff"})
