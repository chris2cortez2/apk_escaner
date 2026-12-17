"""Manejadores de trabajos de la cola."""
import json
from uuid import UUID

from orchestrator.registry import usable


class RetryableError(Exception):
    """Fallo transitorio: el trabajo vuelve a la cola con espera creciente."""


async def process_document(conn, job: dict) -> None:
    """Fase 2: deja el documento listo para revisión con los campos de la plantilla vacíos.

    En la Fase 4 este paso ejecuta OpenCV + OCR + orquestador. Si no hay motores
    habilitados, NO se inventan valores: los campos quedan 'unrecognized' y el
    usuario los completa en la revisión.
    """
    doc_id = UUID(job["payload"]["document_id"])
    cur = await conn.execute(
        "select d.id, d.organization_id, d.template_id, d.status::text, o.settings from documents d "
        "join organizations o on o.id = d.organization_id where d.id = %s for update of d", (doc_id,))
    doc = await cur.fetchone()
    if not doc or doc["status"] not in ("queued", "processing"):
        return  # documento borrado o ya procesado: trabajo idempotente
    await conn.execute("update documents set status = 'processing' where id = %s", (doc_id,))

    cur = await conn.execute(
        "select key from ai_providers where organization_id = %s and enabled", (doc["organization_id"],))
    enabled = {r["key"] for r in await cur.fetchall()}
    engines = usable(enabled, bool(doc["settings"].get("allow_external_ai")))

    if not engines:
        await conn.execute(
            "insert into ai_runs (organization_id, document_id, task_type, status, output) "
            "values (%s, %s, 'ocr', 'skipped', %s)",
            (doc["organization_id"], doc_id, json.dumps({"reason": "no hay motores de IA habilitados"})))
    # Fase 4: aquí se ejecuta el pipeline con `engines`.

    await conn.execute(
        "insert into document_fields (organization_id, document_id, field_key, row_index, status) "
        "select %s, %s, key, -1, 'unrecognized' from field_definitions "
        "where template_id = %s and scope = 'header' and visible "
        "on conflict (document_id, field_key, row_index) do nothing",
        (doc["organization_id"], doc_id, doc["template_id"]))
    await conn.execute("update documents set status = 'review_required' where id = %s", (doc_id,))


HANDLERS = {"process_document": process_document}
