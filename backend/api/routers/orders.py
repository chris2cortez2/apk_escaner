from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from api.deps import CurrentUser, require_role
from core.db import get_conn
from core.errors import not_found
from domain.roles import Role

router = APIRouter(prefix="/orders", tags=["órdenes"])


@router.get("")
async def list_orders(user: CurrentUser = Depends(require_role(Role.viewer)), conn=Depends(get_conn),
                      date_from: date | None = None, date_to: date | None = None,
                      q: str | None = Query(None, max_length=100),
                      limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    cur = await conn.execute(
        "select id, order_number, order_date, client, article, color, weight_kg, status, confirmed_at "
        "from orders where organization_id = %(org)s "
        "and (%(df)s::date is null or order_date >= %(df)s) and (%(dt)s::date is null or order_date <= %(dt)s) "
        "and (%(q)s::text is null or order_number ilike %(like)s or client ilike %(like)s or article ilike %(like)s "
        "     or color ilike %(like)s) "
        "order by order_date desc nulls last, confirmed_at desc limit %(limit)s offset %(offset)s",
        {"org": user.organization_id, "df": date_from, "dt": date_to, "q": q, "like": f"%{q}%",
         "limit": limit, "offset": offset})
    return {"items": await cur.fetchall(), "limit": limit, "offset": offset}


@router.get("/{order_id}")
async def get_order(order_id: UUID, user: CurrentUser = Depends(require_role(Role.viewer)), conn=Depends(get_conn)):
    cur = await conn.execute("select * from orders where id = %s and organization_id = %s",
                             (order_id, user.organization_id))
    order = await cur.fetchone()
    if not order:
        raise not_found("Orden")
    cur = await conn.execute(
        "select line_no, step_group, product_id, product_text, lab_qty, lab_unit::text, plant_qty_kg, "
        "process_note, calc_check::text from order_items where order_id = %s order by line_no", (order_id,))
    order["items"] = await cur.fetchall()
    return order
