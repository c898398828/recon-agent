from datetime import datetime, timezone
from sqlalchemy import select, update
from recon_agent.agent.tool import Tool
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconResult
from recon_agent.shared.audit import audit


class ConfirmDiffTool(Tool):
    name = "confirm_diff"
    description = "单条差异复核通过。≥ 1 万元会被权限引擎拦截要求主管审批。"
    input_schema = {
        "type": "object",
        "properties": {
            "recon_id": {"type": "string"},
            "note": {"type": "string"},
            "amount": {"type": "number"},  # 权限引擎读这个字段
        },
        "required": ["recon_id"],
    }
    permission_level = "L1"

    async def call(self, input: dict, session) -> dict:
        async with SessionLocal() as s:
            r = (await s.execute(
                select(ReconResult).where(ReconResult.recon_id == input["recon_id"])
            )).scalars().first()
            if not r:
                return {"error": "recon_id not found"}

            previous_status = r.status
            await s.execute(
                update(ReconResult)
                .where(ReconResult.recon_id == input["recon_id"])
                .values(
                    status="confirmed",
                    reviewed_by=session.user["id"],
                    reviewed_at=datetime.now(timezone.utc),
                )
            )
            await s.commit()

        await audit.log(
            trace_id=session.trace_id,
            actor=f"user:{session.user['id']}",
            action="confirm_diff",
            target=input["recon_id"],
            payload={"note": input.get("note", ""), "previous_status": previous_status},
        )
        return {"recon_id": input["recon_id"], "status": "confirmed"}
