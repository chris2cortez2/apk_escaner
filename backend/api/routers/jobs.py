from uuid import UUID

from fastapi import APIRouter, Depends

from api.deps import CurrentUser, require_role
from api.schemas import JobOut
from core.db import get_conn
from core.errors import not_found
from domain.roles import Role

router = APIRouter(prefix="/jobs", tags=["trabajos"])


@router.get("/{job_id}", response_model=JobOut)
async def get_job(job_id: UUID, user: CurrentUser = Depends(require_role(Role.operator)), conn=Depends(get_conn)):
    cur = await conn.execute(
        "select id, type, status::text, attempts, last_error from jobs where id = %s and organization_id = %s",
        (job_id, user.organization_id))
    job = await cur.fetchone()
    if not job:
        raise not_found("Trabajo")
    return JobOut(**job)
