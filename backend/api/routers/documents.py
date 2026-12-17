"""Documentos: subida, procesamiento, revisión y confirmación."""
import hashlib
import json
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from psycopg import errors as pgerr
from pydantic import BaseModel, Field

from api.deps import CurrentUser, idempotency_key, require_role
from api.schemas import DocumentIn, DocumentOut, FieldsUpdateIn, JobOut, UploadUrlIn, UploadUrlOut
from core.audit import audit
from core.db import get_conn
from core.errors import AppError, not_found
from domain.quantities import check_plant_quantity, parse_bath_liters, parse_decimal, parse_unit
from domain.roles import Role
from integrations.google import drive
from integrations.storage import StorageBackend, get_storage

router = APIRouter(prefix="/documents", tags=["documentos"])

EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
HEADER_COLUMNS = ("order_number", "order_date", "client", "delivery_note", "pieces", "lot", "article", "color",
                  "weight_kg", "bath_l", "start_time", "end_time", "operator_name", "observations")


async def _load_document(conn, doc_id: UUID, user: CurrentUser, lock: bool = False) -> dict:
    cur = await conn.execute(
        "select * from documents where id = %s and organization_id = %s" + (" for update" if lock else ""),
        (doc_id, user.organization_id))
    doc = await cur.fetchone()
    if not doc:
        raise not_found("Documento")
    return doc


@router.get("")
async def list_documents(user: CurrentUser = Depends(require_role(Role.viewer)), conn=Depends(get_conn),
                         status: str | None = Query(None, pattern=r"^[a-z_]+$"),
                         mine: bool = False, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    cur = await conn.execute(
        "select d.id, d.status::text, d.created_at, d.captured_at, d.last_error, u.full_name as captured_by, "
        "o.id as order_id, o.order_number, "
        "(select count(*) from document_fields f where f.document_id = d.id "
        " and f.status not in ('verified', 'corrected')) as pending_fields "
        "from documents d join users u on u.id = d.captured_by left join orders o on o.document_id = d.id "
        "where d.organization_id = %(org)s and (%(st)s::text is null or d.status::text = %(st)s) "
        "and (not %(mine)s or d.captured_by = %(me)s) "
        "order by d.created_at desc limit %(limit)s offset %(offset)s",
        {"org": user.organization_id, "st": status, "mine": mine, "me": user.id, "limit": limit, "offset": offset})
    return {"items": await cur.fetchall(), "limit": limit, "offset": offset}


@router.post("/upload-url", response_model=UploadUrlOut)
async def create_upload_url(body: UploadUrlIn, user: CurrentUser = Depends(require_role(Role.operator)),
                            conn=Depends(get_conn), storage: StorageBackend = Depends(get_storage)):
    """Indica cómo subir la foto: directo al bucket privado (URL firmada) o a través de la API (Drive)."""
    if await drive.storage_account(conn, user.organization_id):
        return UploadUrlOut(mode="api", storage_key="", upload_url="/api/v1/documents/upload-file", token=None,
                            expires_in=0)
    today = date.today()
    key = f"{user.organization_id}/originals/{today:%Y/%m}/{uuid4()}.{EXT[body.mime_type]}"
    signed = await storage.create_signed_upload(key)
    return UploadUrlOut(storage_key=key, upload_url=signed.url, token=signed.token, expires_in=signed.expires_in)


async def _existing(conn, user: CurrentUser, client_request_id: str, sha256: str) -> DocumentOut | None:
    """Reintento del mismo envío (cola offline): respuesta idéntica. Misma foto con otro envío: duplicado."""
    cur = await conn.execute(
        "select id, status::text from documents where organization_id = %s and client_request_id = %s",
        (user.organization_id, client_request_id))
    if row := await cur.fetchone():
        return DocumentOut(id=row["id"], status=row["status"], created=False)
    cur = await conn.execute(
        "select id from documents where organization_id = %s and sha256 = %s", (user.organization_id, sha256))
    if row := await cur.fetchone():
        raise AppError(409, "duplicate_document", "Esta foto ya fue registrada", {"document_id": str(row["id"])})
    return None


async def _template_id(conn, user: CurrentUser, template: str) -> UUID:
    cur = await conn.execute(
        "select id from form_templates where organization_id = %s and name = %s and active "
        "order by version desc limit 1", (user.organization_id, template))
    tpl = await cur.fetchone()
    if not tpl:
        raise AppError(400, "unknown_template", f"Plantilla desconocida: {template}")
    return tpl["id"]


async def _insert_document(conn, request: Request, user: CurrentUser, template_id: UUID, key: str, sha256: str,
                           mime_type: str, size: int, client_request_id: str,
                           captured_at: datetime | None) -> DocumentOut:
    cur = await conn.execute(
        "insert into documents (organization_id, template_id, storage_original_key, sha256, mime_type, size_bytes, "
        "client_request_id, captured_at, captured_by) values (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "returning id, status::text",
        (user.organization_id, template_id, key, sha256, mime_type, size, client_request_id, captured_at, user.id))
    row = await cur.fetchone()
    await audit(conn, org_id=user.organization_id, actor_id=user.id, action="document.upload",
                entity="documents", entity_id=row["id"], after={"sha256": sha256, "storage": key.split(":")[0]},
                ip=request.client.host if request.client else None)
    return DocumentOut(id=row["id"], status=row["status"], created=True)


@router.post("/upload", response_model=DocumentOut)
async def register_document(body: DocumentIn, request: Request, response: Response,
                            user: CurrentUser = Depends(require_role(Role.operator)), conn=Depends(get_conn)):
    if not body.storage_key.startswith(f"{user.organization_id}/originals/"):
        raise AppError(400, "invalid_storage_key", "La ruta no pertenece a tu organización")
    from core.config import get_settings
    if body.size_bytes > get_settings().max_upload_bytes:
        raise AppError(413, "file_too_large", "La imagen supera el tamaño permitido")
    if found := await _existing(conn, user, body.client_request_id, body.sha256):
        return found
    tpl = await _template_id(conn, user, body.template)
    out = await _insert_document(conn, request, user, tpl, body.storage_key, body.sha256, body.mime_type,
                                 body.size_bytes, body.client_request_id, body.captured_at)
    response.status_code = 201
    return out


@router.post("/upload-file", response_model=DocumentOut)
async def upload_file(request: Request, response: Response, file: UploadFile = File(...),
                      client_request_id: str = Form(..., min_length=8, max_length=128),
                      sha256: str = Form(..., pattern=r"^[0-9a-f]{64}$"),
                      captured_at: datetime | None = Form(None), template: str = Form("orden_proceso"),
                      user: CurrentUser = Depends(require_role(Role.operator)), conn=Depends(get_conn),
                      storage: StorageBackend = Depends(get_storage)):
    """Recibe la foto y la guarda en el Drive de la organización (o en el bucket si no hay Drive)."""
    from core.config import get_settings
    mime = file.content_type or ""
    if mime not in EXT:
        raise AppError(415, "unsupported_type", "Solo se aceptan fotos JPEG, PNG o WebP")
    limit = get_settings().max_upload_bytes
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise AppError(413, "file_too_large", "La imagen supera el tamaño permitido")
    if hashlib.sha256(data).hexdigest() != sha256:
        raise AppError(422, "checksum_mismatch", "La foto llegó incompleta; vuelve a enviarla")
    if found := await _existing(conn, user, client_request_id, sha256):
        return found
    tpl = await _template_id(conn, user, template)
    stamp = (captured_at or datetime.now()).strftime("%Y%m%d-%H%M%S")
    if account := await drive.storage_account(conn, user.organization_id):
        key = await drive.upload(conn, account, f"orden-{stamp}-{sha256[:8]}.{EXT[mime]}", data, mime)
    else:
        key = f"{user.organization_id}/originals/{date.today():%Y/%m}/{uuid4()}.{EXT[mime]}"
        await storage.upload(key, data, mime)
    out = await _insert_document(conn, request, user, tpl, key, sha256, mime, len(data), client_request_id,
                                 captured_at)
    response.status_code = 201
    return out


@router.post("/{doc_id}/process", response_model=JobOut, status_code=202)
async def process_document(doc_id: UUID, key: str = Depends(idempotency_key),
                           user: CurrentUser = Depends(require_role(Role.operator)), conn=Depends(get_conn)):
    doc = await _load_document(conn, doc_id, user, lock=True)
    cur = await conn.execute(
        "select id, type, status::text, attempts, last_error from jobs where organization_id = %s "
        "and idempotency_key = %s", (user.organization_id, key))
    if existing := await cur.fetchone():
        return JobOut(**existing)
    if doc["status"] not in ("uploaded", "failed_pending", "review_required"):
        raise AppError(409, "invalid_state", f"No se puede procesar un documento en estado {doc['status']}")
    cur = await conn.execute(
        "insert into jobs (organization_id, type, payload, idempotency_key) values (%s, 'process_document', %s, %s) "
        "returning id, type, status::text, attempts, last_error",
        (user.organization_id, json.dumps({"document_id": str(doc_id)}), key))
    job = await cur.fetchone()
    await conn.execute("update documents set status = 'queued', last_error = null where id = %s", (doc_id,))
    return JobOut(**job)


@router.get("/{doc_id}/results")
async def get_results(doc_id: UUID, user: CurrentUser = Depends(require_role(Role.viewer)),
                      conn=Depends(get_conn), storage: StorageBackend = Depends(get_storage)):
    doc = await _load_document(conn, doc_id, user)
    cur = await conn.execute(
        "select id, field_key, row_index, raw_value, normalized_value, unit::text, confidence, bbox, crop_key, "
        "status::text, flags from document_fields where document_id = %s order by row_index, field_key", (doc_id,))
    fields = await cur.fetchall()
    for f in fields:
        f["crop_url"] = await storage.create_signed_download(f["crop_key"]) if f["crop_key"] else None
    cur = await conn.execute(
        "select r.id, r.task_type::text, r.status, r.latency_ms, r.error, m.key as model "
        "from ai_runs r left join ai_models m on m.id = r.model_id where r.document_id = %s order by r.created_at",
        (doc_id,))
    runs = await cur.fetchall()
    return {
        "document": {"id": doc["id"], "status": doc["status"], "created_at": doc["created_at"],
                     "last_error": doc["last_error"]},
        "original_url": await storage.create_signed_download(doc["storage_original_key"]),
        "processed_url": (await storage.create_signed_download(doc["storage_processed_key"])
                          if doc["storage_processed_key"] else None),
        "fields": fields,
        "ai_runs": runs,
        "pending_review": sum(1 for f in fields if f["status"] not in ("verified", "corrected")),
    }


class NewField(BaseModel):
    field_key: str = Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=64)
    row_index: int = Field(ge=-1, le=500)
    value: str | None = Field(default=None, max_length=500)
    unit: str | None = None


@router.post("/{doc_id}/fields", status_code=201)
async def add_field(doc_id: UUID, body: NewField, user: CurrentUser = Depends(require_role(Role.operator)),
                    conn=Depends(get_conn)):
    """Agrega a mano un campo o una fila que la IA no detectó."""
    doc = await _load_document(conn, doc_id, user, lock=True)
    if doc["status"] != "review_required":
        raise AppError(409, "invalid_state", "Solo se agregan campos durante la revisión")
    try:
        cur = await conn.execute(
            "insert into document_fields (organization_id, document_id, field_key, row_index, normalized_value, "
            "unit, status) values (%s, %s, %s, %s, %s, %s, 'corrected') returning id",
            (user.organization_id, doc_id, body.field_key, body.row_index, body.value, parse_unit(body.unit)))
    except pgerr.UniqueViolation as e:
        raise AppError(409, "field_exists", "Ese campo ya existe; corrígelo en lugar de agregarlo") from e
    row = await cur.fetchone()
    await conn.execute(
        "insert into correction_history (organization_id, document_field_id, original_value, corrected_value, "
        "corrected_by, verification_status) values (%s, %s, null, %s, %s, 'corrected')",
        (user.organization_id, row["id"], body.value, user.id))
    return {"id": row["id"]}


@router.put("/{doc_id}/fields")
async def update_fields(doc_id: UUID, body: FieldsUpdateIn, user: CurrentUser = Depends(require_role(Role.operator)),
                        conn=Depends(get_conn)):
    doc = await _load_document(conn, doc_id, user, lock=True)
    if doc["status"] != "review_required":
        raise AppError(409, "invalid_state", "El documento no está en revisión")
    updated = 0
    for upd in body.fields:
        cur = await conn.execute(
            "select id, raw_value, normalized_value, unit::text, crop_key, best_ai_run_id, flags "
            "from document_fields where id = %s and document_id = %s for update", (upd.id, doc_id))
        f = await cur.fetchone()
        if not f:
            raise AppError(404, "field_not_found", "Campo no encontrado", {"field_id": str(upd.id)})
        original = f["normalized_value"] if f["normalized_value"] is not None else f["raw_value"]
        flags = list(f["flags"] or [])
        if upd.action == "verify":
            new_value, new_status = original, "verified"
            if new_value is None and "illegible" not in flags:
                raise AppError(422, "empty_field", "Un campo vacío se corrige o se marca como ilegible",
                               {"field_id": str(upd.id)})
        elif upd.action == "correct":
            if upd.value is None or not upd.value.strip():
                raise AppError(422, "value_required", "Falta el valor corregido", {"field_id": str(upd.id)})
            new_value, new_status = upd.value.strip(), "corrected"
            flags = [x for x in flags if x != "illegible"]
        else:
            new_value, new_status = None, "verified"
            flags = sorted(set(flags) | {"illegible"})
        unit = upd.unit or f["unit"]
        await conn.execute(
            "update document_fields set normalized_value = %s, status = %s, flags = %s, unit = %s where id = %s",
            (new_value, new_status, flags, unit, upd.id))
        if upd.action != "verify" or new_value != original:
            model_id = None
            if f["best_ai_run_id"]:
                c2 = await conn.execute("select model_id from ai_runs where id = %s", (f["best_ai_run_id"],))
                model_id = (await c2.fetchone() or {}).get("model_id")
            await conn.execute(
                "insert into correction_history (organization_id, document_field_id, original_value, corrected_value, "
                "ai_run_id, model_id, crop_key, corrected_by, verification_status) "
                "values (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (user.organization_id, upd.id, original, new_value, f["best_ai_run_id"], model_id, f["crop_key"],
                 user.id, new_status))
        updated += 1
    return {"updated": updated}


def _value(field: dict | None) -> str | None:
    if not field or "illegible" in (field["flags"] or []):
        return None
    v = field["normalized_value"] if field["normalized_value"] is not None else field["raw_value"]
    return v.strip() if isinstance(v, str) and v.strip() else None


async def _catalog_version(conn, org_id: UUID) -> UUID:
    """Instantánea del catálogo vigente; crea una versión nueva solo si cambió."""
    cur = await conn.execute(
        "select coalesce(jsonb_agg(jsonb_build_object('id', p.id, 'name', p.name, 'kind', p.kind, "
        "'category', c.name, 'unit', p.default_unit, 'active', p.active, 'aliases', "
        "(select coalesce(jsonb_agg(a.alias order by a.alias), '[]'::jsonb) from product_aliases a "
        "where a.product_id = p.id)) order by p.kind, p.name), '[]'::jsonb) as snap "
        "from products p left join categories c on c.id = p.category_id where p.organization_id = %s", (org_id,))
    snap = (await cur.fetchone())["snap"]
    cur = await conn.execute(
        "select id, snapshot from catalog_versions where organization_id = %s order by version desc limit 1",
        (org_id,))
    last = await cur.fetchone()
    if last and json.dumps(last["snapshot"], sort_keys=True) == json.dumps(snap, sort_keys=True):
        return last["id"]
    cur = await conn.execute(
        "insert into catalog_versions (organization_id, version, snapshot) values (%s, "
        "(select coalesce(max(version), 0) + 1 from catalog_versions where organization_id = %s), %s) returning id",
        (org_id, org_id, json.dumps(snap)))
    return (await cur.fetchone())["id"]


@router.post("/{doc_id}/confirm", status_code=201)
async def confirm_document(doc_id: UUID, request: Request, user: CurrentUser = Depends(require_role(Role.supervisor)),
                           conn=Depends(get_conn)):
    doc = await _load_document(conn, doc_id, user, lock=True)
    if doc["status"] == "confirmed":
        cur = await conn.execute("select id from orders where document_id = %s", (doc_id,))
        return {"order_id": (await cur.fetchone())["id"], "created": False}
    if doc["status"] != "review_required":
        raise AppError(409, "invalid_state", f"No se puede confirmar un documento en estado {doc['status']}")

    cur = await conn.execute("select * from document_fields where document_id = %s", (doc_id,))
    fields = await cur.fetchall()
    pending = [f["field_key"] for f in fields if f["status"] not in ("verified", "corrected")]
    if pending:
        raise AppError(422, "review_incomplete", "Hay campos sin revisar", {"fields": pending})

    header = {f["field_key"]: f for f in fields if f["row_index"] < 0}
    cur = await conn.execute(
        "select key from field_definitions where template_id = %s and scope = 'header' and required",
        (doc["template_id"],))
    missing = [r["key"] for r in await cur.fetchall() if _value(header.get(r["key"])) is None]
    if missing:
        raise AppError(422, "missing_required", "Faltan campos obligatorios", {"fields": missing})

    vals = {k: _value(header.get(k)) for k in HEADER_COLUMNS}
    try:
        order_date = date.fromisoformat(vals["order_date"]) if vals["order_date"] else None
    except ValueError as e:
        raise AppError(422, "invalid_date", "La fecha debe corregirse al formato AAAA-MM-DD") from e
    weight = parse_decimal(vals["weight_kg"])
    bath_field = header.get("bath_l")
    bath = (parse_decimal(vals["bath_l"]) if bath_field and bath_field["status"] == "corrected"
            else parse_bath_liters(vals["bath_l"]))
    pieces = parse_decimal(vals["pieces"])
    for key, raw, parsed in (("weight_kg", vals["weight_kg"], weight), ("bath_l", vals["bath_l"], bath),
                             ("pieces", vals["pieces"], pieces)):
        if raw is not None and parsed is None:
            raise AppError(422, "invalid_number", f"El campo {key} no es un número válido", {"field": key})

    catalog_version_id = await _catalog_version(conn, user.organization_id)
    try:
        cur = await conn.execute(
            "insert into orders (organization_id, document_id, order_number, order_date, client, delivery_note, "
            "pieces, lot, article, color, weight_kg, bath_l, start_time, end_time, operator_name, observations, "
            "catalog_version_id, confirmed_by) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
            "%s, %s, %s) returning id",
            (user.organization_id, doc_id, vals["order_number"], order_date, vals["client"], vals["delivery_note"],
             int(pieces) if pieces is not None else None, vals["lot"], vals["article"], vals["color"], weight, bath,
             vals["start_time"], vals["end_time"], vals["operator_name"], vals["observations"],
             catalog_version_id, user.id))
    except pgerr.UniqueViolation as e:
        raise AppError(409, "duplicate_order", f"La orden Nº {vals['order_number']} ya está registrada") from e
    order_id = (await cur.fetchone())["id"]

    rows: dict[int, dict[str, dict]] = {}
    for f in fields:
        if f["row_index"] >= 0:
            rows.setdefault(f["row_index"], {})[f["field_key"]] = f
    checks = {"ok": 0, "mismatch": 0, "no_data": 0}
    for line_no in sorted(rows):
        r = rows[line_no]
        product_text = _value(r.get("product"))
        if not product_text:
            continue
        cur = await conn.execute(
            "select p.id, p.tolerance from products p left join product_aliases a on a.product_id = p.id "
            "where p.organization_id = %s and p.kind = 'insumo' and p.active "
            "and (lower(p.name) = lower(%s) or lower(a.alias) = lower(%s)) limit 1",
            (user.organization_id, product_text, product_text))
        prod = await cur.fetchone()
        if not prod:
            await conn.execute(
                "insert into catalog_proposals (organization_id, kind, detected_text, document_field_id) "
                "values (%s, 'insumo', %s, %s)", (user.organization_id, product_text, r["product"]["id"]))
        lab = parse_decimal(_value(r.get("lab_qty")))
        unit_field = r.get("lab_unit")
        unit = (parse_unit(_value(unit_field)) if unit_field else None) or (r.get("lab_qty") or {}).get("unit")
        plant = parse_decimal(_value(r.get("plant_qty_kg")))
        tol = (prod or {}).get("tolerance") or {}
        kwargs = {}
        if "abs_kg" in tol:
            kwargs["abs_tol"] = Decimal(str(tol["abs_kg"]))
        if "rel" in tol:
            kwargs["rel_tol"] = Decimal(str(tol["rel"]))
        check = check_plant_quantity(lab, unit, plant, weight, bath, **kwargs)
        checks[check.status] += 1
        step = parse_decimal(_value(r.get("step_group")))
        await conn.execute(
            "insert into order_items (organization_id, order_id, line_no, step_group, product_id, product_text, "
            "lab_qty, lab_unit, plant_qty_kg, process_note, calc_check) "
            "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (user.organization_id, order_id, line_no, int(step) if step is not None else 0,
             prod["id"] if prod else None, product_text, lab, unit, plant, _value(r.get("process_note")),
             check.status))

    await conn.execute("update documents set status = 'confirmed' where id = %s", (doc_id,))
    await audit(conn, org_id=user.organization_id, actor_id=user.id, action="order.confirm", entity="orders",
                entity_id=order_id, after={"order_number": vals["order_number"], "checks": checks},
                ip=request.client.host if request.client else None)
    return {"order_id": order_id, "created": True, "calc_checks": checks}
