from .db import SessionLocal
from .orm import AuditLog


class AuditLogger:
    async def log(
        self,
        trace_id: str,
        actor: str,
        action: str,
        target: str | None = None,
        payload: dict | None = None,
    ) -> None:
        async with SessionLocal() as s:
            s.add(AuditLog(
                trace_id=trace_id, actor=actor, action=action,
                target=target, payload=payload,
            ))
            await s.commit()


audit = AuditLogger()
