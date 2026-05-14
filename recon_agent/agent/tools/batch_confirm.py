from datetime import datetime, timezone
from sqlalchemy import select, update
from recon_agent.agent.tool import Tool
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconResult
from recon_agent.shared.audit import audit


class BatchConfirmTool(Tool):
    name = "batch_confirm"
    description = "批量复核确认,按 filter 匹配并限制 max_count。强制需要主管二级审批。"
    input_schema = {
        "type": "object",
        "properties": {
            "filter": {
                "type": "object",
                "properties": {
                    "batch_id": {"type": "string"},
                    "diff_type": {"type": "string"},
                },
            },
            "max_count": {"type": "integer", "minimum": 1, "maximum": 1000},
        },
        "required": ["filter", "max_count"],
    }
    permission_level = "L2"

    async def call(self, input: dict, session) -> dict:
        flt = input["filter"]
        max_count = input["max_count"]

        async with SessionLocal() as s:
            stmt = select(ReconResult).where(ReconResult.status == "diff")
            if flt.get("batch_id"):
                stmt = stmt.where(ReconResult.batch_id == flt["batch_id"])
            if flt.get("diff_type"):
                stmt = stmt.where(ReconResult.diff_type == flt["diff_type"])
            stmt = stmt.limit(max_count)
            rows = (await s.execute(stmt)).scalars().all()

            ids = [r.recon_id for r in rows]
            if ids:
                await s.execute(
                    update(ReconResult)
                    .where(ReconResult.recon_id.in_(ids))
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
            action="batch_confirm",
            target=flt.get("batch_id", ""),
            payload={"filter": flt, "confirmed_ids": ids},
        )
        return {"confirmed_count": len(ids), "recon_ids": ids}
