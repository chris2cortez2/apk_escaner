from fastapi import APIRouter, Depends

from api.deps import CurrentUser, require_role
from core.db import get_conn
from domain.roles import Role

router = APIRouter(tags=["panel"])


@router.get("/dashboard")
async def dashboard(user: CurrentUser = Depends(require_role(Role.viewer)), conn=Depends(get_conn)):
    org = user.organization_id
    cur = await conn.execute(
        "select status::text, count(*)::int as n from documents where organization_id = %s group by status", (org,))
    by_status = {r["status"]: r["n"] for r in await cur.fetchall()}
    cur = await conn.execute(
        "select count(*) filter (where confirmed_at >= date_trunc('day', now()))::int as today, "
        "count(*) filter (where confirmed_at >= date_trunc('week', now()))::int as week, count(*)::int as total "
        "from orders where organization_id = %s", (org,))
    orders = await cur.fetchone()
    cur = await conn.execute(
        "select count(*)::int as n from catalog_proposals where organization_id = %s and status = 'pending'", (org,))
    proposals = (await cur.fetchone())["n"]
    cur = await conn.execute(
        "select count(*) filter (where calc_check = 'mismatch')::int as mismatch, count(*)::int as total "
        "from order_items where organization_id = %s", (org,))
    checks = await cur.fetchone()
    return {"documents_by_status": by_status, "orders": orders, "pending_proposals": proposals,
            "item_checks": checks}


@router.get("/templates/{name}/fields")
async def template_fields(name: str, user: CurrentUser = Depends(require_role(Role.viewer)), conn=Depends(get_conn)):
    cur = await conn.execute(
        "select f.key, f.label, f.scope, f.data_type, f.required, f.sort_order, f.visible, f.validation "
        "from field_definitions f join form_templates t on t.id = f.template_id "
        "where t.organization_id = %s and t.name = %s and t.active "
        "and t.version = (select max(version) from form_templates where organization_id = %s and name = %s) "
        "order by f.sort_order", (user.organization_id, name, user.organization_id, name))
    return {"template": name, "fields": await cur.fetchall()}
