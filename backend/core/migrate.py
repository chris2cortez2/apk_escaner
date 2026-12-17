"""Aplica las migraciones SQL de database/ en orden y registra las aplicadas.

Uso:
    alby-migrate                  # migraciones
    alby-migrate --seed           # migraciones + datos iniciales
    alby-migrate --local-auth     # antes, el stub de auth para Postgres local (no Supabase)
"""
import argparse
import hashlib
import os
import sys
from pathlib import Path

import psycopg

from core.config import get_settings

# En el repo: <raíz>/database. En la imagen Docker: ALBY_DATABASE_DIR=/app/database
ROOT = Path(os.environ.get("ALBY_DATABASE_DIR", Path(__file__).resolve().parents[2] / "database"))


def _apply(conn: psycopg.Connection, path: Path, kind: str) -> None:
    sql = path.read_text(encoding="utf-8")
    digest = hashlib.sha256(sql.encode()).hexdigest()
    row = conn.execute("select sha256 from schema_migrations where name = %s", (f"{kind}/{path.name}",)).fetchone()
    if row:
        if row[0] != digest and kind == "migrations":
            raise SystemExit(f"La migración {path.name} cambió después de aplicarse; crea una nueva.")
        return
    with conn.transaction():
        conn.execute(sql)
        conn.execute("insert into schema_migrations (name, sha256) values (%s, %s)",
                     (f"{kind}/{path.name}", digest))
    print(f"aplicada {kind}/{path.name}")


def migrate(database_url: str, seed: bool = False, local_auth: bool = False) -> None:
    with psycopg.connect(database_url, autocommit=True) as conn:
        if local_auth:
            conn.execute((ROOT / "local" / "auth_stub.sql").read_text(encoding="utf-8"))
        conn.execute("create table if not exists schema_migrations ("
                     "name text primary key, sha256 text not null, applied_at timestamptz default now())")
        for p in sorted((ROOT / "migrations").glob("*.sql")):
            _apply(conn, p, "migrations")
        if seed:
            for p in sorted((ROOT / "seed").glob("*.sql")):
                _apply(conn, p, "seed")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", action="store_true")
    ap.add_argument("--local-auth", action="store_true")
    ap.add_argument("--database-url")
    a = ap.parse_args(argv)
    migrate(a.database_url or get_settings().database_url, seed=a.seed, local_auth=a.local_auth)


if __name__ == "__main__":
    main(sys.argv[1:])
