from sqlalchemy import select
from recon_agent.agent.tool import Tool
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconResult, AuditLog


class ReplayMatchPathTool(Tool):
    name = "replay_match_path"
    description = "回放某条对账结果的规则命中链:match_path 字段 + 相关 audit_log。"
    input_schema = {
        "type": "object",
        "properties": {"recon_id": {"type": "string"}},
        "required": ["recon_id"],
    }
    permission_level = "L0"

    async def call(self, input: dict, session) -> dict:
        async with SessionLocal() as s:
            r = (await s.execute(
                select(ReconResult).where(ReconResult.recon_id == input["recon_id"])
            )).scalars().first()
            if not r:
                return {"error": "recon_id not found"}
            audit_rows = (await s.execute(
                select(AuditLog)
                .where(AuditLog.trace_id == r.trace_id)
                .order_by(AuditLog.ts)
            )).scalars().all()
        return {
            "recon_id": r.recon_id,
            "match_path": r.match_path,
            "audit_trail": [
                {
                    "ts": str(a.ts),
                    "actor": a.actor,
                    "action": a.action,
                    "target": a.target,
                    "payload": a.payload,
                }
                for a in audit_rows
            ],
        }
