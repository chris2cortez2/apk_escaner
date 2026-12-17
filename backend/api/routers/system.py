import httpx
from fastapi import APIRouter, Depends

from api.deps import CurrentUser, current_user
from api.schemas import LoginIn, RefreshIn
from core.config import get_settings
from core.db import get_conn
from core.errors import AppError

router = APIRouter(tags=["sistema"])


@router.get("/health")
async def health(conn=Depends(get_conn)):
    cur = await conn.execute(
        "select count(*) filter (where status = 'queued') as queued, "
        "count(*) filter (where status = 'running') as running from jobs")
    row = await cur.fetchone()
    return {"status": "ok", "database": "ok", "jobs": row}


async def _supabase_token(grant: str, body: dict) -> dict:
    s = get_settings()
    if not s.supabase_url or not s.supabase_anon_key:
        raise AppError(500, "auth_not_configured", "Supabase Auth no está configurado")
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(f"{s.supabase_url.rstrip('/')}/auth/v1/token", params={"grant_type": grant},
                              headers={"apikey": s.supabase_anon_key}, json=body)
    if r.status_code >= 400:
        raise AppError(401, "invalid_credentials", "Credenciales inválidas")
    data = r.json()
    return {k: data.get(k) for k in ("access_token", "refresh_token", "expires_in", "token_type")}


@router.post("/auth/login")
async def login(body: LoginIn):
    """Alternativa al SDK de Supabase para clientes que no lo usan."""
    return await _supabase_token("password", {"email": body.email, "password": body.password})


@router.post("/auth/refresh")
async def refresh(body: RefreshIn):
    return await _supabase_token("refresh_token", {"refresh_token": body.refresh_token})


@router.get("/me")
async def me(user: CurrentUser = Depends(current_user)):
    return {"id": user.id, "organization_id": user.organization_id, "full_name": user.full_name,
            "role": user.role.name}
