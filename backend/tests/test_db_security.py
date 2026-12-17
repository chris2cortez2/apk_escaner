"""RLS, tablas de solo inserción y cola concurrente, directamente en la base."""
import psycopg
import pytest

from tests.conftest import ALBY, OTHER, TEST_URL


def as_user(conn, auth_id):
    conn.execute("set role authenticated")
    conn.execute("select set_config('request.jwt.claim.sub', %s, false)", (str(auth_id),))


def test_rls_isolates_organizations(database, db):
    db.execute("insert into categories (organization_id, name) values (%s, 'Secreta')", (OTHER,))
    with psycopg.connect(TEST_URL, autocommit=True) as c:
        as_user(c, database["viewer"])
        names = [r[0] for r in c.execute("select name from categories")]
        assert "Secreta" not in names and "Auxiliares" in names


def test_clients_cannot_read_google_tokens(database):
    with psycopg.connect(TEST_URL, autocommit=True) as c:
        as_user(c, database["admin"])
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("select * from google_accounts")


def test_non_admin_cannot_edit_catalog(database):
    with psycopg.connect(TEST_URL, autocommit=True) as c:
        as_user(c, database["operator"])
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("insert into categories (organization_id, name) values (%s, 'Hack')", (ALBY,))


def test_audit_log_is_append_only(db):
    db.execute("insert into audit_logs (organization_id, action, entity) values (%s, 'x', 'y')", (ALBY,))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        db.execute("delete from audit_logs")


def test_claim_job_skips_locked_rows(db):
    db.execute("delete from jobs where type = 'noop'")
    for i in range(2):
        db.execute("insert into jobs (organization_id, type, idempotency_key) values (%s, 'noop', %s)",
                   (ALBY, f"noop-{i}"))
    with psycopg.connect(TEST_URL) as a, psycopg.connect(TEST_URL) as b:
        ja = a.execute("select id from claim_job('a', array['noop'])").fetchone()
        jb = b.execute("select id from claim_job('b', array['noop'])").fetchone()
        assert ja and jb and ja != jb
        a.rollback()
        b.rollback()


def test_order_requires_reviewed_fields(db, database):
    uid = db.execute("select id from users where auth_user_id = %s", (database["supervisor"],)).fetchone()[0]
    doc = db.execute(
        "insert into documents (organization_id, storage_original_key, sha256, mime_type, size_bytes, "
        "client_request_id, captured_by) values (%s, 'k', %s, 'image/png', 1, 'req-trigger-1', %s) returning id",
        (ALBY, "a" * 64, uid)).fetchone()[0]
    db.execute("insert into document_fields (organization_id, document_id, field_key, status) "
               "values (%s, %s, 'client', 'uncertain')", (ALBY, doc))
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute("insert into orders (organization_id, document_id, order_number, confirmed_by) "
                   "values (%s, %s, '999', %s)", (ALBY, doc, uid))
