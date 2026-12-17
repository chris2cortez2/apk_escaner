"""Verificación de los JWT emitidos por Supabase Auth.

Admite los dos modos de Supabase:
- Claves de firma asimétricas (recomendado): se validan con el JWKS público del proyecto.
- Secreto HS256 heredado: si SUPABASE_JWT_SECRET está definido.
"""
from dataclasses import dataclass
from functools import lru_cache

import jwt

from core.config import get_settings
from core.errors import AppError


@dataclass(frozen=True)
class TokenClaims:
    sub: str
    email: str | None
    raw: dict


@lru_cache
def _jwks_client(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True, lifespan=600)


def verify_token(token: str) -> TokenClaims:
    s = get_settings()
    try:
        if s.supabase_jwt_secret:
            claims = jwt.decode(token, s.supabase_jwt_secret, algorithms=["HS256"],
                                audience=s.supabase_jwt_audience)
        else:
            if not s.supabase_url:
                raise AppError(500, "auth_not_configured", "SUPABASE_URL no está configurada")
            key = _jwks_client(s.jwks_url).get_signing_key_from_jwt(token)
            claims = jwt.decode(token, key.key, algorithms=["ES256", "RS256"],
                                audience=s.supabase_jwt_audience)
    except jwt.ExpiredSignatureError as e:
        raise AppError(401, "token_expired", "La sesión expiró") from e
    except (jwt.PyJWTError, jwt.PyJWKClientError) as e:
        raise AppError(401, "invalid_token", "Token inválido") from e
    if not claims.get("sub"):
        raise AppError(401, "invalid_token", "Token sin sujeto")
    return TokenClaims(sub=claims["sub"], email=claims.get("email"), raw=claims)
