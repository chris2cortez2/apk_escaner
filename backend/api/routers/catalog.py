from fastapi import APIRouter, Depends
from psycopg import errors as pgerr

from api.deps import CurrentUser, require_role
from api.schemas import CategoryIn, ProductIn
from core.audit import audit
from core.db import get_conn
from core.errors import AppError
from domain.roles import Role

router = APIRouter(prefix="/catalog", tags=["catálogo"])


@router.get("")
async def get_catalog(user: CurrentUser = Depends(require_role(Role.operator)), conn=Depends(get_conn)):
    cur = await conn.execute(
        "select id, name, active, sort_order from categories where organization_id = %s order by sort_order, name",
        (user.organization_id,))
    categories = await cur.fetchall()
    cur = await conn.execute(
        "select p.id, p.name, p.kind::text, p.category_id, p.default_unit::text, p.active, "
        "coalesce(array_agg(a.alias order by a.alias) filter (where a.alias is not null), '{}') as aliases "
        "from products p left join product_aliases a on a.product_id = p.id where p.organization_id = %s "
        "group by p.id order by p.kind, p.name", (user.organization_id,))
    products = await cur.fetchall()
    cur = await conn.execute(
        "select max(version) as v from catalog_versions where organization_id = %s", (user.organization_id,))
    return {"categories": categories, "products": products, "version": (await cur.fetchone())["v"]}


@router.post("/categories", status_code=201)
async def create_category(body: CategoryIn, user: CurrentUser = Depends(require_role(Role.admin)),
                          conn=Depends(get_conn)):
    try:
        cur = await conn.execute(
            "insert into categories (organization_id, name, sort_order) values (%s, %s, %s) returning id",
            (user.organization_id, body.name.strip(), body.sort_order))
    except pgerr.UniqueViolation as e:
        raise AppError(409, "duplicate_category", "La categoría ya existe") from e
    row = await cur.fetchone()
    await audit(conn, org_id=user.organization_id, actor_id=user.id, action="catalog.category.create",
                entity="categories", entity_id=row["id"], after=body.model_dump())
    return row


@router.post("/products", status_code=201)
async def create_product(body: ProductIn, user: CurrentUser = Depends(require_role(Role.admin)),
                         conn=Depends(get_conn)):
    if body.category_id:
        cur = await conn.execute("select 1 from categories where id = %s and organization_id = %s",
                                 (body.category_id, user.organization_id))
        if not await cur.fetchone():
            raise AppError(400, "invalid_category", "Categoría inexistente")
    try:
        cur = await conn.execute(
            "insert into products (organization_id, category_id, kind, name, default_unit) "
            "values (%s, %s, %s, %s, %s) returning id",
            (user.organization_id, body.category_id, body.kind, body.name.strip(), body.default_unit))
    except pgerr.UniqueViolation as e:
        raise AppError(409, "duplicate_product", "El producto ya existe") from e
    row = await cur.fetchone()
    for alias in {a.strip() for a in body.aliases if a.strip()}:
        await conn.execute(
            "insert into product_aliases (organization_id, product_id, alias) values (%s, %s, %s) "
            "on conflict do nothing", (user.organization_id, row["id"], alias))
    await audit(conn, org_id=user.organization_id, actor_id=user.id, action="catalog.product.create",
                entity="products", entity_id=row["id"], after=body.model_dump(mode="json"))
    return row
