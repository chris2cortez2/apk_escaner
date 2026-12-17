"""Dependencias comunes: usuario actual, roles e idempotencia."""
from dataclasses import dataclass
from uuid import UUID

from fastapi import Depends, Header

from core.auth import verify_token
from core.db import get_conn
from core.errors import AppError
from domain.roles import Role


@dataclass(frozen=True)
class CurrentUser:
    id: UUID
    auth_user_id: UUID
    organization_id: UUID
    full_name: str
    role: Role
    org_settings: dict


async def current_user(authorization: str | None = Header(None), conn=Depends(get_conn)) -> CurrentUser:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AppError(401, "missing_token", "Falta el token de acceso")
    claims = verify_token(authorization.split(" ", 1)[1].strip())
    cur = await conn.execute(
        "select u.id, u.auth_user_id, u.organization_id, u.full_name, u.role::text as role, o.settings "
        "from users u join organizations o on o.id = u.organization_id "
        "where u.auth_user_id = %s and u.active", (claims.sub,))
    row = await cur.fetchone()
    if not row:
        row = await _accept_invitation(conn, claims)
    if not row:
        raise AppError(403, "user_not_registered", "El usuario no pertenece a ninguna organización activa")
    return CurrentUser(id=row["id"], auth_user_id=row["auth_user_id"], organization_id=row["organization_id"],
                       full_name=row["full_name"], role=Role[row["role"]], org_settings=row["settings"])


def _email_verified(claims) -> bool:
    meta = claims.raw.get("user_metadata") or {}
    app = claims.raw.get("app_metadata") or {}
    return bool(meta.get("email_verified")) or app.get("provider") == "google"


async def _accept_invitation(conn, claims) -> dict | None:
    """Primer ingreso de alguien invitado (p. ej. con "Continuar con Google"): crea su usuario."""
    if not claims.email or not _email_verified(claims):
        return None
    cur = await conn.execute(
        "select u.id from users u where u.auth_user_id = %s", (claims.sub,))
    if await cur.fetchone():   # existe pero está desactivado: no se reactiva solo
        return None
    cur = await conn.execute(
        "select id, organization_id, full_name, role from user_invitations where email = %s "
        "and accepted_at is null for update", (claims.email.strip().lower(),))
    inv = await cur.fetchone()
    if not inv:
        return None
    meta = claims.raw.get("user_metadata") or {}
    name = inv["full_name"] or meta.get("full_name") or meta.get("name") or claims.email.split("@")[0]
    cur = await conn.execute(
        "insert into users (organization_id, auth_user_id, full_name, role) values (%s, %s, %s, %s) returning id",
        (inv["organization_id"], claims.sub, name, inv["role"]))
    new_id = (await cur.fetchone())["id"]
    await conn.execute("update user_invitations set accepted_at = now(), accepted_by = %s where id = %s",
                       (new_id, inv["id"]))
    from core.audit import audit
    await audit(conn, org_id=inv["organization_id"], actor_id=new_id, action="user.join", entity="users",
                entity_id=new_id, after={"email": claims.email, "role": inv["role"]})
    cur = await conn.execute(
        "select u.id, u.auth_user_id, u.organization_id, u.full_name, u.role::text as role, o.settings "
        "from users u join organizations o on o.id = u.organization_id where u.id = %s", (new_id,))
    return await cur.fetchone()


def require_role(minimum: Role):
    async def checker(user: CurrentUser = Depends(current_user)) -> CurrentUser:
        if user.role < minimum:
            raise AppError(403, "forbidden", f"Se requiere el rol {minimum.name}")
        return user
    return checker


def idempotency_key(idempotency_key: str | None = Header(None, alias="Idempotency-Key")) -> str:
    if not idempotency_key or not (8 <= len(idempotency_key) <= 128):
        raise AppError(400, "idempotency_key_required", "La cabecera Idempotency-Key es obligatoria (8-128 caracteres)")
    return idempotency_key
