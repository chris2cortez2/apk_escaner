"""Pruebas contra un Postgres real (TEST_DATABASE_ADMIN_URL), sin Supabase.

Se crea una base temporal, se aplican migraciones + stub de auth + semillas,
y se emiten JWT HS256 de prueba.
"""
import os
import time
import uuid

import psycopg
import pytest
import pytest_asyncio
from psycopg import sql

ADMIN_URL = os.environ.get("TEST_DATABASE_ADMIN_URL", "postgresql://postgres@localhost:5432/postgres")
DB_NAME = f"alby_test_{uuid.uuid4().hex[:8]}"
JWT_SECRET = "test-secret-with-at-least-32-characters!!"


def _db_url(name: str) -> str:
    base, _, query = ADMIN_URL.partition("?")
    base = base.rsplit("/", 1)[0] + "/" + name
    return base + ("?" + query if query else "")


TEST_URL = _db_url(DB_NAME)
os.environ.update({
    "ENVIRONMENT": "test",
    "DATABASE_URL": TEST_URL,
    "SUPABASE_JWT_SECRET": JWT_SECRET,
    "SUPABASE_URL": "",
    "TOKEN_ENCRYPTION_KEYS": "q3UgQ4mRk1m3PZ0nY8dB2yq4Gm8xL6rT0vS5wZ1aC7E=",
    "GOOGLE_CLIENT_ID": "test-client.apps.googleusercontent.com",
    "GOOGLE_CLIENT_SECRET": "test-secret",
    "GOOGLE_REDIRECT_URI": "http://test/api/v1/google/callback",
    "PUBLIC_API_URL": "http://test",
    "WEB_ADMIN_URL": "https://panel.test",
})

ALBY = uuid.UUID("00000000-0000-4000-8000-0000000a1b11")
OTHER = uuid.UUID("00000000-0000-4000-8000-0000000b0b22")


@pytest.fixture(scope="session")
def database():
    with psycopg.connect(ADMIN_URL, autocommit=True) as c:
        c.execute(sql.SQL("create database {}").format(sql.Identifier(DB_NAME)))
    from core.migrate import migrate
    migrate(TEST_URL, seed=True, local_auth=True)
    users = {}
    with psycopg.connect(TEST_URL, autocommit=True) as c:
        c.execute("insert into organizations (id, name) values (%s, 'Otra empresa')", (OTHER,))
        for name, org, role in [("admin", ALBY, "admin"), ("supervisor", ALBY, "supervisor"),
                                ("operator", ALBY, "operator"), ("viewer", ALBY, "viewer"),
                                ("outsider", OTHER, "admin")]:
            auth_id = uuid.uuid4()
            c.execute("insert into auth.users (id, email) values (%s, %s)", (auth_id, f"{name}@example.test"))
            c.execute("insert into users (organization_id, auth_user_id, full_name, role) values (%s, %s, %s, %s)",
                      (org, auth_id, name.title(), role))
            users[name] = auth_id
        c.execute("insert into form_templates (organization_id, name) values (%s, 'orden_proceso')", (OTHER,))
    yield users
    from core.db import _pool  # noqa: F401
    with psycopg.connect(ADMIN_URL, autocommit=True) as c:
        c.execute(sql.SQL("drop database if exists {} with (force)").format(sql.Identifier(DB_NAME)))


def make_token(sub: uuid.UUID, exp_in: int = 3600) -> str:
    import jwt
    now = int(time.time())
    return jwt.encode({"sub": str(sub), "aud": "authenticated", "iat": now, "exp": now + exp_in,
                       "role": "authenticated"}, JWT_SECRET, algorithm="HS256")


@pytest_asyncio.fixture(scope="session")
async def client(database):
    import httpx

    from api.main import create_app
    from core.db import close_pool
    app = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c
    await close_pool()


@pytest.fixture
def auth(database):
    def _h(who: str, **extra) -> dict:
        return {"Authorization": f"Bearer {make_token(database[who])}", **extra}
    return _h


@pytest.fixture
def db(database):
    with psycopg.connect(TEST_URL, autocommit=True) as c:
        yield c
