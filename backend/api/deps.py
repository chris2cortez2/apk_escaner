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
        raise AppError(403, "user_not_registered", "El usuario no pertenece a ninguna organización activa")
    return CurrentUser(id=row["id"], auth_user_id=row["auth_user_id"], organization_id=row["organization_id"],
                       full_name=row["full_name"], role=Role[row["role"]], org_settings=row["settings"])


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
