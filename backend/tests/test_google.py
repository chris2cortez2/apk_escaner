"""Cuenta de Google: conexión OAuth, fotos en Drive con enlaces firmados, e invitaciones."""
import hashlib
import json
import time
import uuid
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest

from integrations.google import oauth

pytestmark = pytest.mark.asyncio(loop_scope="session")
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"


class FakeGoogle:
    """Imita los endpoints de Google que usa la app."""

    def __init__(self):
        self.files: dict[str, bytes] = {}
        self.calls: list[str] = []
        self.revoked = False
        self.n = 0

    def handler(self, req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        self.calls.append(f"{req.method} {req.url.host}{req.url.path}")
        if req.url.path == "/token":
            form = parse_qs(req.content.decode())
            if self.revoked and form["grant_type"] == ["refresh_token"]:
                return httpx.Response(400, json={"error": "invalid_grant"})
            idt = jwt.encode({"sub": "google-sub-1", "email": "alby.fotos@gmail.com"}, "x" * 32)
            return httpx.Response(200, json={"access_token": f"at-{time.time()}", "expires_in": 3599,
                                             "refresh_token": "rt-secret", "id_token": idt,
                                             "scope": f"openid email {DRIVE_SCOPE}"})
        if req.url.path == "/revoke":
            return httpx.Response(200)
        assert req.headers["authorization"].startswith("Bearer at-")
        if req.url.path == "/drive/v3/files" and req.method == "POST":
            self.n += 1
            return httpx.Response(200, json={"id": f"folder{self.n}"})
        if req.url.path == "/upload/drive/v3/files":
            assert "uploadType=multipart" in url
            self.n += 1
            fid = f"file{self.n}"
            body = req.content
            self.files[fid] = body.split(b"\r\n\r\n", 2)[2].rsplit(b"\r\n--", 1)[0]
            return httpx.Response(200, json={"id": fid})
        if req.url.path.startswith("/drive/v3/files/"):
            fid = req.url.path.rsplit("/", 1)[1]
            if "alt=media" in url:
                return httpx.Response(200, content=self.files[fid]) if fid in self.files else httpx.Response(404)
            return httpx.Response(200, json={"id": fid, "trashed": False})
        return httpx.Response(500)


@pytest.fixture
def google(monkeypatch):
    fake = FakeGoogle()
    monkeypatch.setattr(oauth, "transport", httpx.MockTransport(fake.handler))
    oauth._cache.clear()
    yield fake
    oauth._cache.clear()


async def connect(client, auth) -> httpx.Response:
    r = await client.post("/api/v1/google/connect", headers=auth("admin"), json={})
    assert r.status_code == 200, r.text
    q = parse_qs(urlparse(r.json()["url"]).query)
    assert q["access_type"] == ["offline"] and DRIVE_SCOPE in q["scope"][0] and q["code_challenge_method"] == ["S256"]
    return await client.get("/api/v1/google/callback", params={"code": "c0de", "state": q["state"][0]})


async def send_photo(client, auth, content: bytes, req_id: str) -> httpx.Response:
    return await client.post(
        "/api/v1/documents/upload-file", headers=auth("operator"),
        data={"client_request_id": req_id, "sha256": hashlib.sha256(content).hexdigest()},
        files={"file": ("foto.jpg", content, "image/jpeg")})


async def test_only_admin_connects(client, auth):
    assert (await client.post("/api/v1/google/connect", headers=auth("supervisor"), json={})).status_code == 403


async def test_callback_rejects_forged_state(client):
    r = await client.get("/api/v1/google/callback", params={"code": "x", "state": "falso"})
    assert r.status_code == 303 and "result=error" in r.headers["location"]


async def test_drive_flow(client, auth, google, db):
    r = await connect(client, auth)
    assert r.status_code == 303 and r.headers["location"].startswith("https://panel.test/#/google?result=ok")
    st = (await client.get("/api/v1/google/status", headers=auth("admin"))).json()
    acc = st["accounts"][0]
    assert st["configured"] and acc["email"] == "alby.fotos@gmail.com" and acc["use_for_storage"]
    assert "refresh_token" not in json.dumps(st)
    enc = db.execute("select refresh_token_enc from google_accounts where id = %s", (acc["id"],)).fetchone()[0]
    assert b"rt-secret" not in bytes(enc)   # cifrado

    r = await client.post("/api/v1/documents/upload-url", headers=auth("operator"),
                          json={"mime_type": "image/jpeg", "client_request_id": "req-drive-0"})
    assert r.json()["mode"] == "api"

    photo = b"\xff\xd8\xff" + uuid.uuid4().bytes * 100
    r = await send_photo(client, auth, photo, "req-drive-1")
    assert r.status_code == 201 and r.json()["created"], r.text
    doc_id = r.json()["id"]
    uploads = [c for c in google.calls if "/upload/" in c]
    assert len(uploads) == 1
    # reintento de la cola offline: no vuelve a subir
    r2 = await send_photo(client, auth, photo, "req-drive-1")
    assert r2.status_code == 200 and not r2.json()["created"]
    assert len([c for c in google.calls if "/upload/" in c]) == 1
    # misma foto, otro envío: duplicado
    assert (await send_photo(client, auth, photo, "req-drive-2")).json()["code"] == "duplicate_document"
    # foto dañada en el camino
    bad = await client.post("/api/v1/documents/upload-file", headers=auth("operator"),
                            data={"client_request_id": "req-drive-3", "sha256": "0" * 64},
                            files={"file": ("f.jpg", b"abc", "image/jpeg")})
    assert bad.json()["code"] == "checksum_mismatch"

    key = db.execute("select storage_original_key from documents where id = %s", (doc_id,)).fetchone()[0]
    assert key.startswith(f"gdrive:{acc['id']}:")
    res = (await client.get(f"/api/v1/documents/{doc_id}/results", headers=auth("viewer"))).json()
    url = res["original_url"]
    assert url.startswith("http://test/api/v1/files/")
    img = await client.get(url.removeprefix("http://test"))
    assert img.status_code == 200 and img.content == photo and img.headers["content-type"] == "image/jpeg"
    assert (await client.get(url.removeprefix("http://test")[:-3] + "AAA")).status_code == 403

    # el permiso se retira en Google: la cuenta queda marcada para reconectar
    google.revoked = True
    oauth._cache.clear()
    r = await send_photo(client, auth, b"\xff\xd8" + uuid.uuid4().bytes, "req-drive-4")
    assert r.status_code == 502 and r.json()["code"] == "google_reconnect_required"
    assert db.execute("select status from google_accounts where id = %s", (acc["id"],)).fetchone()[0] == "error"

    # reconectar y luego desconectar
    google.revoked = False
    assert "result=ok" in (await connect(client, auth)).headers["location"]
    r = await client.delete(f"/api/v1/google/accounts/{acc['id']}", headers=auth("admin"))
    assert r.status_code == 200
    row = db.execute("select status, refresh_token_enc from google_accounts where id = %s", (acc["id"],)).fetchone()
    assert row == ("revoked", None)
    r = await client.post("/api/v1/documents/upload-url", headers=auth("operator"),
                          json={"mime_type": "image/jpeg", "client_request_id": "req-drive-5"})
    assert r.json()["mode"] == "direct"
    # sin Drive, la subida por la API usa el almacenamiento normal
    r = await send_photo(client, auth, b"\xff\xd8" + uuid.uuid4().bytes, "req-drive-6")
    assert r.status_code == 201


def google_token(sub: uuid.UUID, email: str, verified: bool = True) -> str:
    from tests.conftest import JWT_SECRET
    now = int(time.time())
    claims = {"sub": str(sub), "aud": "authenticated", "iat": now, "exp": now + 600, "email": email,
              "app_metadata": {"provider": "google" if verified else "email"},
              "user_metadata": {"full_name": "Ana Pérez", "email_verified": verified}}
    return jwt.encode(claims, JWT_SECRET, algorithm="HS256")


async def test_invitation_signs_in_with_google(client, auth, db):
    assert (await client.post("/api/v1/users/invitations", headers=auth("supervisor"),
                              json={"email": "ana@example.test"})).status_code == 403
    r = await client.post("/api/v1/users/invitations", headers=auth("admin"),
                          json={"email": "Ana@Example.test", "role": "supervisor"})
    assert r.status_code == 201, r.text
    dup = await client.post("/api/v1/users/invitations", headers=auth("admin"), json={"email": "ana@example.test"})
    assert dup.json()["code"] == "already_invited"

    stranger = uuid.uuid4()
    db.execute("insert into auth.users (id, email) values (%s, 'nadie@example.test')", (stranger,))
    bearer = f"Bearer {google_token(stranger, 'nadie@example.test')}"
    r = await client.get("/api/v1/me", headers={"Authorization": bearer})
    assert r.json()["code"] == "user_not_registered"

    ana = uuid.uuid4()
    db.execute("insert into auth.users (id, email) values (%s, 'ana@example.test')", (ana,))
    unverified = google_token(ana, "ana@example.test", verified=False)
    assert (await client.get("/api/v1/me", headers={"Authorization": f"Bearer {unverified}"})).status_code == 403
    r = await client.get("/api/v1/me", headers={"Authorization": f"Bearer {google_token(ana, 'ana@example.test')}"})
    assert r.status_code == 200 and r.json()["role"] == "supervisor" and r.json()["full_name"] == "Ana Pérez"

    lst = (await client.get("/api/v1/users", headers=auth("admin"))).json()
    assert any(u["email"] == "ana@example.test" for u in lst["users"])
    assert not any(i["email"] == "ana@example.test" for i in lst["invitations"])
    ana_id = next(u["id"] for u in lst["users"] if u["email"] == "ana@example.test")
    r = await client.patch(f"/api/v1/users/{ana_id}", headers=auth("admin"), json={"active": False})
    assert r.status_code == 200
    # desactivada: no se reactiva sola con otra invitación
    await client.post("/api/v1/users/invitations", headers=auth("admin"), json={"email": "ana@example.test"})
    r = await client.get("/api/v1/me", headers={"Authorization": f"Bearer {google_token(ana, 'ana@example.test')}"})
    assert r.status_code == 403
