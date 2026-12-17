"""Usuarios e invitaciones. Quien entra (con Google o correo) y tiene invitación se da de alta solo."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from psycopg import errors as pgerr
from pydantic import BaseModel, Field

from api.deps import CurrentUser, require_role
from core.audit import audit
from core.db import get_conn
from core.errors import AppError, not_found
from domain.roles import Role

router = APIRouter(prefix="/users", tags=["usuarios"])
RoleName = Literal["viewer", "operator", "supervisor", "admin"]


@router.get("")
async def list_users(user: CurrentUser = Depends(require_role(Role.admin)), conn=Depends(get_conn)):
    cur = await conn.execute(
        "select u.id, u.full_name, u.role::text as role, u.active, u.created_at, a.email "
        "from users u left join auth.users a on a.id = u.auth_user_id "
        "where u.organization_id = %s order by u.full_name", (user.organization_id,))
    users = await cur.fetchall()
    cur = await conn.execute(
        "select id, email, full_name, role::text as role, created_at from user_invitations "
        "where organization_id = %s and accepted_at is null order by created_at desc", (user.organization_id,))
    return {"users": users, "invitations": await cur.fetchall()}


class InviteIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    full_name: str | None = Field(default=None, max_length=120)
    role: RoleName = "operator"


@router.post("/invitations", status_code=201)
async def invite(body: InviteIn, request: Request, user: CurrentUser = Depends(require_role(Role.admin)),
                 conn=Depends(get_conn)):
    email = body.email.strip().lower()
    cur = await conn.execute("select 1 from users u join auth.users a on a.id = u.auth_user_id "
                             "where lower(a.email) = %s", (email,))
    if await cur.fetchone():
        raise AppError(409, "user_exists", "Ese correo ya tiene acceso")
    try:
        cur = await conn.execute(
            "insert into user_invitations (organization_id, email, full_name, role, invited_by) "
            "values (%s, %s, %s, %s, %s) returning id",
            (user.organization_id, email, body.full_name, body.role, user.id))
    except pgerr.UniqueViolation as e:
        raise AppError(409, "already_invited", "Ese correo ya tiene una invitación pendiente") from e
    inv_id = (await cur.fetchone())["id"]
    await audit(conn, org_id=user.organization_id, actor_id=user.id, action="user.invite", entity="user_invitations",
                entity_id=inv_id, after={"email": email, "role": body.role},
                ip=request.client.host if request.client else None)
    return {"id": inv_id}


@router.delete("/invitations/{inv_id}")
async def cancel_invitation(inv_id: UUID, user: CurrentUser = Depends(require_role(Role.admin)),
                            conn=Depends(get_conn)):
    cur = await conn.execute("delete from user_invitations where id = %s and organization_id = %s "
                             "and accepted_at is null returning email", (inv_id, user.organization_id))
    row = await cur.fetchone()
    if not row:
        raise not_found("Invitación")
    await audit(conn, org_id=user.organization_id, actor_id=user.id, action="user.invite_cancel",
                entity="user_invitations", entity_id=inv_id, before=row)
    return {"ok": True}


class UserPatch(BaseModel):
    role: RoleName | None = None
    active: bool | None = None


@router.patch("/{user_id}")
async def update_user(user_id: UUID, body: UserPatch, user: CurrentUser = Depends(require_role(Role.admin)),
                      conn=Depends(get_conn)):
    if user_id == user.id:
        raise AppError(409, "self_change", "No puedes cambiar tu propio rol ni desactivarte")
    cur = await conn.execute("select role::text as role, active from users where id = %s and organization_id = %s "
                             "for update", (user_id, user.organization_id))
    before = await cur.fetchone()
    if not before:
        raise not_found("Usuario")
    await conn.execute("update users set role = coalesce(%s::user_role, role), active = coalesce(%s, active) "
                       "where id = %s", (body.role, body.active, user_id))
    await audit(conn, org_id=user.organization_id, actor_id=user.id, action="user.update", entity="users",
                entity_id=user_id, before=before, after=body.model_dump(exclude_none=True))
    return {"ok": True}
