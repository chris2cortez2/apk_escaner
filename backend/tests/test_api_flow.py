"""Flujo completo: subir -> procesar -> revisar -> confirmar, con permisos y antiduplicados."""
import hashlib
import uuid

import pytest

from worker.main import run_once

pytestmark = pytest.mark.asyncio(loop_scope="session")


def sha(n: str) -> str:
    return hashlib.sha256(n.encode()).hexdigest()


async def upload(client, auth, who="operator", seed=None):
    seed = seed or uuid.uuid4().hex
    r = await client.post("/api/v1/documents/upload-url", headers=auth(who),
                          json={"mime_type": "image/jpeg", "client_request_id": f"req-{seed}"})
    assert r.status_code == 200, r.text
    key = r.json()["storage_key"]
    body = {"storage_key": key, "sha256": sha(seed), "mime_type": "image/jpeg", "size_bytes": 123456,
            "client_request_id": f"req-{seed}"}
    r = await client.post("/api/v1/documents/upload", headers=auth(who), json=body)
    return r, body


async def test_health_and_me(client, auth):
    r = await client.get("/api/v1/health")
    assert r.status_code == 200 and r.json()["database"] == "ok"
    r = await client.get("/api/v1/me", headers=auth("supervisor"))
    assert r.status_code == 200 and r.json()["role"] == "supervisor"


async def test_requires_valid_token(client):
    assert (await client.get("/api/v1/me")).status_code == 401
    r = await client.get("/api/v1/me", headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401 and r.json()["code"] == "invalid_token"


async def test_expired_token(client, database):
    from tests.conftest import make_token
    r = await client.get("/api/v1/me", headers={"Authorization": f"Bearer {make_token(database['admin'], -10)}"})
    assert r.json()["code"] == "token_expired"


async def test_viewer_cannot_upload(client, auth):
    r = await client.post("/api/v1/documents/upload-url", headers=auth("viewer"),
                          json={"mime_type": "image/jpeg", "client_request_id": "req-viewer-1"})
    assert r.status_code == 403


async def test_upload_is_idempotent_and_rejects_duplicates(client, auth):
    r, body = await upload(client, auth)
    assert r.status_code == 201 and r.json()["created"]
    doc_id = r.json()["id"]
    # mismo envío repetido (cola offline): misma respuesta, sin duplicar
    r2 = await client.post("/api/v1/documents/upload", headers=auth("operator"), json=body)
    assert r2.status_code == 200 and r2.json() == {"id": doc_id, "status": "uploaded", "created": False}
    # misma foto con otro identificador: duplicado
    r3 = await client.post("/api/v1/documents/upload", headers=auth("operator"),
                           json={**body, "client_request_id": "req-other-0001"})
    assert r3.status_code == 409 and r3.json()["details"]["document_id"] == doc_id


async def test_storage_key_must_belong_to_org(client, auth):
    _, body = await upload(client, auth)
    body = {**body, "storage_key": f"{uuid.uuid4()}/originals/x.jpg", "client_request_id": "req-foreign-1",
            "sha256": sha("foreign")}
    r = await client.post("/api/v1/documents/upload", headers=auth("operator"), json=body)
    assert r.status_code == 400


async def test_other_org_cannot_read_document(client, auth):
    r, _ = await upload(client, auth)
    r = await client.get(f"/api/v1/documents/{r.json()['id']}/results", headers=auth("outsider"))
    assert r.status_code == 404


async def _process(client, auth, doc_id):
    headers = auth("operator", **{"Idempotency-Key": f"proc-{doc_id}"})
    r = await client.post(f"/api/v1/documents/{doc_id}/process", headers=headers)
    assert r.status_code == 202, r.text
    # repetir con la misma clave devuelve el mismo trabajo
    r2 = await client.post(f"/api/v1/documents/{doc_id}/process", headers=headers)
    assert r2.json()["id"] == r.json()["id"]
    while await run_once("test-worker", ["process_document"]):
        pass
    job = await client.get(f"/api/v1/jobs/{r.json()['id']}", headers=auth("operator"))
    assert job.json()["status"] == "done"


async def test_process_requires_idempotency_key(client, auth):
    r, _ = await upload(client, auth)
    r = await client.post(f"/api/v1/documents/{r.json()['id']}/process", headers=auth("operator"))
    assert r.status_code == 400 and r.json()["code"] == "idempotency_key_required"


async def test_full_flow(client, auth, db):
    r, _ = await upload(client, auth)
    doc_id = r.json()["id"]
    await _process(client, auth, doc_id)

    res = (await client.get(f"/api/v1/documents/{doc_id}/results", headers=auth("operator"))).json()
    assert res["document"]["status"] == "review_required"
    assert res["original_url"].startswith("memory://")
    assert res["ai_runs"][0]["status"] == "skipped"          # sin motores: no se inventan datos
    fields = {f["field_key"]: f for f in res["fields"]}
    assert all(f["status"] == "unrecognized" for f in fields.values())

    # no se puede confirmar con campos sin revisar
    r = await client.post(f"/api/v1/documents/{doc_id}/confirm", headers=auth("supervisor"))
    assert r.status_code == 422 and r.json()["code"] == "review_incomplete"

    values = {"order_number": "005227", "client": "Alby S.R.L.", "order_date": "2026-10-31",
              "article": "Jersey Poliéster", "color": "Marfil", "weight_kg": "180", "pieces": "9"}
    updates = [{"id": f["id"], "action": "correct", "value": values[k]} if k in values
               else {"id": f["id"], "action": "illegible"} for k, f in fields.items()]
    r = await client.put(f"/api/v1/documents/{doc_id}/fields", headers=auth("operator"), json={"fields": updates})
    assert r.status_code == 200 and r.json()["updated"] == len(fields)

    # filas de insumos agregadas a mano (Baño vacío -> calc_check = no_data para g/L)
    rows = [("Antifoam K 50", "0,08", "g/L", "0,115"), ("Amarillo Hispacron 4G-W", "0,0016", "%", "0,002")]
    for i, (prod, lab, unit, plant) in enumerate(rows):
        for key, val in (("product", prod), ("lab_qty", lab), ("lab_unit", unit), ("plant_qty_kg", plant)):
            r = await client.post(f"/api/v1/documents/{doc_id}/fields", headers=auth("operator"),
                                  json={"field_key": key, "row_index": i, "value": val})
            assert r.status_code == 201, r.text

    # un operador no puede confirmar
    assert (await client.post(f"/api/v1/documents/{doc_id}/confirm", headers=auth("operator"))).status_code == 403

    r = await client.post(f"/api/v1/documents/{doc_id}/confirm", headers=auth("supervisor"))
    assert r.status_code == 201, r.text
    order_id = r.json()["order_id"]
    assert r.json()["calc_checks"] == {"ok": 1, "mismatch": 0, "no_data": 1}

    # confirmar dos veces no duplica
    r2 = await client.post(f"/api/v1/documents/{doc_id}/confirm", headers=auth("supervisor"))
    assert r2.json() == {"order_id": order_id, "created": False}

    order = (await client.get(f"/api/v1/orders/{order_id}", headers=auth("viewer"))).json()
    assert order["order_number"] == "005227" and order["bath_l"] is None
    items = order["items"]
    assert items[0]["product_id"] is not None                # alias del catálogo
    assert items[1]["product_id"] is None                    # desconocido: no se agrega solo
    prop = db.execute("select status::text from catalog_proposals where detected_text = %s",
                      ("Amarillo Hispacron 4G-W",)).fetchone()
    assert prop == ("pending",)
    n = db.execute("select count(*) from correction_history ch join document_fields f on f.id = ch.document_field_id "
                   "where f.document_id = %s", (doc_id,)).fetchone()[0]
    assert n == len(fields) + 8
    assert order["catalog_version_id"] is not None


async def test_duplicate_order_number(client, auth):
    r, _ = await upload(client, auth)
    doc_id = r.json()["id"]
    await _process(client, auth, doc_id)
    res = (await client.get(f"/api/v1/documents/{doc_id}/results", headers=auth("operator"))).json()
    values = {"order_number": "005227", "client": "X", "order_date": "2026-10-31", "article": "Y",
              "color": "Z", "weight_kg": "100"}
    updates = [{"id": f["id"], "action": "correct", "value": values[f["field_key"]]} if f["field_key"] in values
               else {"id": f["id"], "action": "illegible"} for f in res["fields"]]
    await client.put(f"/api/v1/documents/{doc_id}/fields", headers=auth("operator"), json={"fields": updates})
    r = await client.post(f"/api/v1/documents/{doc_id}/confirm", headers=auth("supervisor"))
    assert r.status_code == 409 and r.json()["code"] == "duplicate_order"


async def test_external_providers_disabled_by_default(client, auth):
    r = (await client.get("/api/v1/ai/providers", headers=auth("admin"))).json()
    assert r["external_ai_allowed"] is False
    assert all(not p["enabled"] for p in r["providers"] if p["kind"] == "external")


async def test_catalog_admin_only(client, auth):
    body = {"name": "Leucophor BP-35", "aliases": ["Leucophor BP 35"]}
    assert (await client.post("/api/v1/catalog/products", headers=auth("operator"), json=body)).status_code == 403
    r = await client.post("/api/v1/catalog/products", headers=auth("admin"), json=body)
    assert r.status_code == 201
    r = await client.post("/api/v1/catalog/products", headers=auth("admin"), json=body)
    assert r.status_code == 409


async def test_list_documents_dashboard_and_template(client, auth):
    r, _ = await upload(client, auth)
    doc_id = r.json()["id"]
    lst = (await client.get("/api/v1/documents?status=uploaded", headers=auth("viewer"))).json()["items"]
    assert any(d["id"] == doc_id for d in lst)
    assert all(d["status"] == "uploaded" for d in lst)
    mine = (await client.get("/api/v1/documents?mine=true", headers=auth("supervisor"))).json()["items"]
    assert all(d["id"] != doc_id for d in mine)
    dash = (await client.get("/api/v1/dashboard", headers=auth("viewer"))).json()
    assert dash["documents_by_status"]["uploaded"] >= 1
    tpl = (await client.get("/api/v1/templates/orden_proceso/fields", headers=auth("operator"))).json()
    assert [f["key"] for f in tpl["fields"]][:3] == ["order_number", "client", "order_date"]
    other = (await client.get("/api/v1/documents", headers=auth("outsider"))).json()["items"]
    assert all(d["id"] != doc_id for d in other)
