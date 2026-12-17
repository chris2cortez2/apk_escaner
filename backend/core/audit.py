import json
from uuid import UUID


async def audit(conn, *, org_id: UUID, actor_id: UUID | None, action: str, entity: str,
                entity_id: UUID | None = None, before: dict | None = None, after: dict | None = None,
                ip: str | None = None) -> None:
    await conn.execute(
        "insert into audit_logs (organization_id, actor_id, action, entity, entity_id, before, after, ip) "
        "values (%s, %s, %s, %s, %s, %s, %s, %s)",
        (org_id, actor_id, action, entity, entity_id,
         json.dumps(before, default=str) if before is not None else None,
         json.dumps(after, default=str) if after is not None else None, ip))
