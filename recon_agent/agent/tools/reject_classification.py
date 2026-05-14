from datetime import datetime, timezone
from sqlalchemy import select, update
from recon_agent.agent.tool import Tool
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconResult
from recon_agent.shared.audit import audit


class RejectClassificationTool(Tool):
    name = "reject_classification"
    description = "驳回 LLM 归因,把记录置为 pending_manual 等待人工重新归因。"
    input_schema = {
        "type": "object",
        "properties": {
            "recon_id": {"type": "string"},
            "reason": {"type": "string"},
        },
        "required": ["recon_id", "reason"],
    }
    permission_level = "L1"

    async def call(self, input: dict, session) -> dict:
        async with SessionLocal() as s:
            r = (await s.execute(
                select(ReconResult).where(ReconResult.recon_id == input["recon_id"])
            )).scalars().first()
            if not r:
                return {"error": "recon_id not found"}
            previous_type = r.diff_type
            await s.execute(
                update(ReconResult)
                .where(ReconResult.recon_id == input["recon_id"])
                .values(
                    status="pending_manual",
                    reviewed_by=session.user["id"],
                    reviewed_at=datetime.now(timezone.utc),
                )
            )
            await s.commit()
        await audit.log(
            trace_id=session.trace_id,
            actor=f"user:{session.user['id']}",
            action="reject_classification",
            target=input["recon_id"],
            payload={"reason": input["reason"], "previous_type": previous_type},
        )
        return {"recon_id": input["recon_id"], "status": "pending_manual"}
