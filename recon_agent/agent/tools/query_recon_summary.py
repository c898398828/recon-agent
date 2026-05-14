from sqlalchemy import select, desc
from recon_agent.agent.tool import Tool
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconBatch


class QueryReconSummaryTool(Tool):
    name = "query_recon_summary"
    description = (
        "查询某批次的对账摘要(匹配率、各类差异分布、Top N)。"
        "不传 batch_id 时默认取最近一次 success 批次。"
    )
    input_schema = {
        "type": "object",
        "properties": {"batch_id": {"type": "string"}},
    }
    permission_level = "L0"

    async def call(self, input: dict, session) -> dict:
        async with SessionLocal() as s:
            if input.get("batch_id"):
                stmt = select(ReconBatch).where(ReconBatch.batch_id == input["batch_id"])
            else:
                stmt = (
                    select(ReconBatch)
                    .where(ReconBatch.status == "success")
                    .order_by(desc(ReconBatch.finished_at))
                    .limit(1)
                )
            batch = (await s.execute(stmt)).scalars().first()

        if not batch:
            return {"error": "batch not found"}

        summary = batch.summary or {}
        m = summary.get("matches_count", 0)
        d = summary.get("diffs_count", 0)
        total = m + d
        return {
            "batch_id": batch.batch_id,
            "status": batch.status,
            "matches_count": m,
            "diffs_count": d,
            "match_rate": (m / total) if total else 0.0,
            "diffs_by_type": summary.get("diffs_by_type", {}),
        }
