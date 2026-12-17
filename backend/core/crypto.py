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
