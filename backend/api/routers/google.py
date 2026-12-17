"""Cuenta de Google de la organización: conectar, elegir para fotos (Drive) y desconectar."""
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from api.deps import CurrentUser, require_role
from core.audit import audit
from core.config import get_settings
from core.crypto import current_key_id, decrypt, encrypt, seal, unseal
from core.db import get_conn
from core.errors import AppError, not_found
from domain.roles import Role
from integrations.google import oauth

router = APIRouter(prefix="/google", tags=["google"])
STATE_TTL_S = 600


@router.get("/status")
async def status(user: CurrentUser = Depends(require_role(Role.admin)), conn=Depends(get_conn)):
    cur = await conn.execute(
        "select id, email, status, use_for_storage, scopes, created_at, updated_at from google_accounts "
        "where organization_id = %s and status <> 'revoked' order by created_at", (user.organization_id,))
    return {"configured": get_settings().google_enabled, "accounts": await cur.fetchall()}


class ConnectIn(BaseModel):
    login_hint: str | None = Field(default=None, max_length=254)


@router.post("/connect")
async def connect(body: ConnectIn, user: CurrentUser = Depends(require_role(Role.admin))):
    """URL de Google para autorizar el Drive de la organización. El navegador del admin la abre."""
    oauth.require_configured()
    verifier, challenge = oauth.new_pkce()
    state = seal({"org": str(user.organization_id), "user": str(user.id), "v": verifier})
    return {"url": oauth.authorization_url(state, challenge, body.login_hint)}


def _back(result: str, message: str = "") -> RedirectResponse:
    base = get_settings().web_admin_url.rstrip("/")
    return RedirectResponse(f"{base}/#/google?result={result}&message={quote(message)}", status_code=303)


@router.get("/callback", include_in_schema=False)
async def callback(request: Request, conn=Depends(get_conn), code: str | None = None,
                   state: str | None = Query(None, max_length=4096), error: str | None = None):
    """Google vuelve aquí; no lleva el token de la app, por eso todo viaja en el 'state' cifrado."""
    if error:
        return _back("error", "Se canceló la autorización en Google")
    if not code or not state:
        return _back("error", "Respuesta incompleta de Google")
    try:
        st = unseal(state, ttl=STATE_TTL_S)
    except ValueError:
        return _back("error", "El enlace venció; vuelve a intentarlo")
    cur = await conn.execute("select id from users where id = %s and organization_id = %s and role = 'admin' "
                             "and active", (st["user"], st["org"]))
    if not await cur.fetchone():
        return _back("error", "Solo un administrador puede conectar la cuenta")
    try:
        grant = await oauth.exchange_code(code, st["v"])
    except AppError:
        return _back("error", "Google rechazó la autorización")
    if oauth.SCOPES[-1] not in grant.scopes:
        return _back("error", "Debes permitir el acceso a Google Drive para guardar las fotos")

    cur = await conn.execute("select id, refresh_token_enc from google_accounts where organization_id = %s "
                             "and google_sub = %s", (st["org"], grant.sub))
    existing = await cur.fetchone()
    refresh = grant.refresh_token
    if not refresh and not (existing and existing["refresh_token_enc"]):
        return _back("error", "Google no entregó un permiso duradero; quita el acceso de la app en tu cuenta "
                              "de Google y conéctala otra vez")
    enc = encrypt(refresh) if refresh else existing["refresh_token_enc"]
    cur = await conn.execute(
        "insert into google_accounts (organization_id, google_sub, email, scopes, refresh_token_enc, token_key_id, "
        "status, connected_by) values (%s, %s, %s, %s, %s, %s, 'connected', %s) "
        "on conflict (organization_id, google_sub) do update set email = excluded.email, scopes = excluded.scopes, "
        "refresh_token_enc = excluded.refresh_token_enc, token_key_id = excluded.token_key_id, status = 'connected', "
        "connected_by = excluded.connected_by returning id",
        (st["org"], grant.sub, grant.email, grant.scopes, enc, current_key_id(), st["user"]))
    account_id = (await cur.fetchone())["id"]
    oauth.forget(str(account_id))
    # La primera cuenta conectada se usa para las fotos
    await conn.execute(
        "update google_accounts set use_for_storage = true where id = %s and not exists ("
        "select 1 from google_accounts where organization_id = %s and use_for_storage and status = 'connected' "
        "and id <> %s)", (account_id, st["org"], account_id))
    await audit(conn, org_id=UUID(st["org"]), actor_id=UUID(st["user"]), action="google.connect",
                entity="google_accounts", entity_id=account_id, after={"email": grant.email, "scopes": grant.scopes},
                ip=request.client.host if request.client else None)
    return _back("ok", grant.email)


async def _account(conn, user: CurrentUser, account_id: UUID) -> dict:
    cur = await conn.execute("select * from google_accounts where id = %s and organization_id = %s "
                             "and status <> 'revoked' for update", (account_id, user.organization_id))
    acc = await cur.fetchone()
    if not acc:
        raise not_found("Cuenta de Google")
    return acc


@router.put("/accounts/{account_id}/storage")
async def use_for_storage(account_id: UUID, user: CurrentUser = Depends(require_role(Role.admin)),
                          conn=Depends(get_conn)):
    acc = await _account(conn, user, account_id)
    if acc["status"] != "connected":
        raise AppError(409, "google_reconnect_required", "Vuelve a conectar esta cuenta antes de usarla")
    await conn.execute("update google_accounts set use_for_storage = false where organization_id = %s",
                       (user.organization_id,))
    await conn.execute("update google_accounts set use_for_storage = true where id = %s", (account_id,))
    await audit(conn, org_id=user.organization_id, actor_id=user.id, action="google.storage",
                entity="google_accounts", entity_id=account_id)
    return {"ok": True}


@router.delete("/accounts/{account_id}")
async def disconnect(account_id: UUID, user: CurrentUser = Depends(require_role(Role.admin)),
                     conn=Depends(get_conn)):
    """Revoca el permiso en Google. Las fotos siguen en ese Drive, pero la app ya no podrá mostrarlas."""
    acc = await _account(conn, user, account_id)
    if acc["refresh_token_enc"]:
        try:
            await oauth.revoke(decrypt(acc["refresh_token_enc"]))
        except Exception:  # noqa: BLE001 - revocar es lo mejor posible; igual se borra el token local
            pass
    oauth.forget(str(account_id))
    await conn.execute("update google_accounts set status = 'revoked', refresh_token_enc = null, "
                       "use_for_storage = false where id = %s", (account_id,))
    await audit(conn, org_id=user.organization_id, actor_id=user.id, action="google.disconnect",
                entity="google_accounts", entity_id=account_id, before={"email": acc["email"]})
    return {"ok": True}
