from sqlalchemy import select
from recon_agent.agent.tool import Tool
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconResult, DiffHistory


async def _embed(text_input: str) -> list[float]:
    # 占位:Phase 6 接入真实 bge-m3。MVP 用零向量,纯靠规则。
    return [0.0] * 1024


class QueryHistoryTool(Tool):
    name = "query_history"
    description = (
        "用 pgvector 检索与当前 recon 相似的历史差异"
        "(仅供参考,不得用于自动归因)。"
    )
    input_schema = {
        "type": "object",
        "properties": {
            "recon_id": {"type": "string"},
            "top_k": {"type": "integer", "minimum": 1, "maximum": 20, "default": 5},
        },
        "required": ["recon_id"],
    }
    permission_level = "L0"

    async def call(self, input: dict, session) -> dict:
        top_k = input.get("top_k", 5)
        async with SessionLocal() as s:
            r = (await s.execute(
                select(ReconResult).where(ReconResult.recon_id == input["recon_id"])
            )).scalars().first()
            if not r:
                return {"error": "recon_id not found"}

            text_input = f"{r.diff_type} {r.diff_amount} {r.match_path}"
            emb = await _embed(text_input)

            distance = DiffHistory.embedding.cosine_distance(emb).label("distance")
            stmt = (
                select(
                    DiffHistory.recon_id,
                    DiffHistory.diff_type,
                    DiffHistory.resolution,
                    distance,
                )
                .order_by(distance)
                .limit(top_k)
            )
            rows = (await s.execute(stmt)).all()

        return {
            "recon_id": input["recon_id"],
            "similar": [
                {
                    "recon_id": row[0],
                    "diff_type": row[1],
                    "resolution": row[2],
                    "distance": float(row[3]),
                }
                for row in rows
            ],
            "note": "仅供参考,归因决策必须基于当前数据",
        }
