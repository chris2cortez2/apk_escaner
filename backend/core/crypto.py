"""Cifrado de secretos (tokens OAuth) con rotación de claves.

TOKEN_ENCRYPTION_KEYS="clave_nueva,clave_vieja": se cifra con la primera y se
descifra con cualquiera. Genera una clave con:
    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
"""
from cryptography.fernet import Fernet, MultiFernet

from core.config import get_settings


def _cipher() -> MultiFernet:
    keys = [k.strip() for k in get_settings().token_encryption_keys.split(",") if k.strip()]
    if not keys:
        raise RuntimeError("TOKEN_ENCRYPTION_KEYS no está configurada")
    return MultiFernet([Fernet(k) for k in keys])


def encrypt(plain: str) -> bytes:
    return _cipher().encrypt(plain.encode())


def decrypt(token: bytes) -> str:
    return _cipher().decrypt(bytes(token)).decode()


def current_key_id() -> str:
    """Huella corta de la clave con la que se cifra hoy (para saber qué rotar)."""
    import hashlib
    first = get_settings().token_encryption_keys.split(",")[0].strip()
    return hashlib.sha256(first.encode()).hexdigest()[:12]


def seal(data: dict) -> str:
    """Empaqueta datos firmados y cifrados (p. ej. el 'state' de OAuth)."""
    import json
    return _cipher().encrypt(json.dumps(data).encode()).decode()


def unseal(token: str, ttl: int) -> dict:
    import json

    from cryptography.fernet import InvalidToken
    try:
        return json.loads(_cipher().decrypt(token.encode(), ttl=ttl))
    except (InvalidToken, ValueError) as e:
        raise ValueError("token inválido o vencido") from e


def _hmac_key() -> bytes:
    import hashlib
    keys = get_settings().token_encryption_keys.split(",")[0].strip()
    if not keys:
        raise RuntimeError("TOKEN_ENCRYPTION_KEYS no está configurada")
    return hashlib.sha256(b"alby-file-url:" + keys.encode()).digest()


def sign_value(value: str, expires_at: int) -> str:
    import base64
    import hashlib
    import hmac
    mac = hmac.new(_hmac_key(), f"{value}|{expires_at}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac[:20]).decode().rstrip("=")


def check_signature(value: str, expires_at: int, signature: str) -> bool:
    import hmac
    import time
    return expires_at >= time.time() and hmac.compare_digest(sign_value(value, expires_at), signature)
