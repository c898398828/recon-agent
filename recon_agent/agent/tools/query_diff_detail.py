from sqlalchemy import select
from recon_agent.agent.tool import Tool
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconResult


class QueryDiffDetailTool(Tool):
    name = "query_diff_detail"
    description = "按 recon_id 查询单条差异详情(原始字段 + 匹配路径)。"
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
        return {
            "recon_id": r.recon_id,
            "batch_id": r.batch_id,
            "status": r.status,
            "diff_type": r.diff_type,
            "diff_amount": float(r.diff_amount) if r.diff_amount is not None else 0.0,
            "confidence": r.confidence,
            "biz_keys": r.biz_keys,
            "entry_ids": r.entry_ids,
            "match_path": r.match_path,
            "reviewed_by": r.reviewed_by,
        }
