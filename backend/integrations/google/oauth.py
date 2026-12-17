"""OAuth 2.0 de Google para la cuenta de la organización (servidor web, con PKCE).

Documentación: https://developers.google.com/identity/protocols/oauth2/web-server
El refresh token se guarda cifrado (Fernet) y nunca sale del servidor.
"""
import base64
import hashlib
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
import jwt

from core.config import get_settings
from core.errors import AppError

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
# drive.file: solo los archivos que crea la app (alcance no sensible). Sheets se suma en la Fase 6.
SCOPES = ["openid", "email", "https://www.googleapis.com/auth/drive.file"]


def require_configured() -> None:
    if not get_settings().google_enabled:
        raise AppError(503, "google_not_configured",
                       "Falta configurar GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET y GOOGLE_REDIRECT_URI")


def new_pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


def authorization_url(state: str, challenge: str, login_hint: str | None = None) -> str:
    s = get_settings()
    params = {
        "client_id": s.google_client_id, "redirect_uri": s.google_redirect_uri, "response_type": "code",
        "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "consent",
        "include_granted_scopes": "true", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
    }
    if login_hint:
        params["login_hint"] = login_hint
    return f"{AUTH_URL}?{urlencode(params)}"


@dataclass(frozen=True)
class GoogleGrant:
    sub: str
    email: str
    refresh_token: str | None
    access_token: str
    expires_in: int
    scopes: list[str]


async def exchange_code(code: str, verifier: str, client: httpx.AsyncClient | None = None) -> GoogleGrant:
    s = get_settings()
    async with (client or http_client()) as c:
        r = await c.post(TOKEN_URL, data={
            "code": code, "client_id": s.google_client_id, "client_secret": s.google_client_secret,
            "redirect_uri": s.google_redirect_uri, "grant_type": "authorization_code", "code_verifier": verifier})
    if r.status_code >= 400:
        raise AppError(502, "google_oauth_error", "Google rechazó la autorización", {"status": r.status_code})
    data = r.json()
    # El id_token llega directo de Google por TLS; no hace falta validar la firma (doc. de OpenID de Google).
    claims = jwt.decode(data["id_token"], options={"verify_signature": False})
    return GoogleGrant(sub=claims["sub"], email=claims.get("email", ""), refresh_token=data.get("refresh_token"),
                       access_token=data["access_token"], expires_in=int(data.get("expires_in", 3600)),
                       scopes=data.get("scope", "").split())


# Las pruebas sustituyen el transporte HTTP para no llamar a Google.
transport: httpx.AsyncBaseTransport | None = None


def http_client(timeout: float = 20) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=timeout, transport=transport)


class TokenRevoked(Exception):
    pass


_cache: dict[str, tuple[str, float]] = {}


async def access_token(account_id: str, refresh_token: str, client: httpx.AsyncClient | None = None) -> str:
    """Access token vigente (caché en memoria hasta 1 min antes de vencer)."""
    hit = _cache.get(account_id)
    if hit and hit[1] > time.time() + 60:
        return hit[0]
    s = get_settings()
    async with (client or http_client()) as c:
        r = await c.post(TOKEN_URL, data={"client_id": s.google_client_id, "client_secret": s.google_client_secret,
                                          "refresh_token": refresh_token, "grant_type": "refresh_token"})
    if r.status_code == 400 and r.json().get("error") == "invalid_grant":
        _cache.pop(account_id, None)
        raise TokenRevoked(account_id)
    if r.status_code >= 400:
        raise AppError(502, "google_oauth_error", "No se pudo renovar el acceso a Google", {"status": r.status_code})
    data = r.json()
    _cache[account_id] = (data["access_token"], time.time() + int(data.get("expires_in", 3600)))
    return data["access_token"]


def forget(account_id: str) -> None:
    _cache.pop(account_id, None)


async def revoke(token: str) -> None:
    async with http_client(15) as c:
        await c.post(REVOKE_URL, data={"token": token})
