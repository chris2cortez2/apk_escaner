from fastapi import APIRouter, Depends

from api.deps import CurrentUser, require_role
from core.db import get_conn
from domain.roles import Role

router = APIRouter(prefix="/ai", tags=["ia"])


@router.get("/providers")
async def list_providers(user: CurrentUser = Depends(require_role(Role.admin)), conn=Depends(get_conn)):
    cur = await conn.execute(
        "select id, key, kind::text, enabled, base_url, secret_ref is not null as has_secret "
        "from ai_providers where organization_id = %s order by kind, key", (user.organization_id,))
    return {"external_ai_allowed": bool(user.org_settings.get("allow_external_ai")),
            "providers": await cur.fetchall()}


@router.get("/models")
async def list_models(user: CurrentUser = Depends(require_role(Role.admin)), conn=Depends(get_conn)):
    cur = await conn.execute(
        "select m.id, p.key as provider, m.key, m.version, m.task_types::text[], m.enabled, m.cost_per_call "
        "from ai_models m join ai_providers p on p.id = m.provider_id where m.organization_id = %s "
        "order by p.key, m.key", (user.organization_id,))
    return {"models": await cur.fetchall()}
