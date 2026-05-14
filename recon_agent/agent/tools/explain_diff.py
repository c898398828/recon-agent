from sqlalchemy import select
from recon_agent.agent.tool import Tool
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconResult
from recon_agent.shared.llm import get_llm


EXPLAIN_PROMPT = """请基于以下对账差异,用一句话给会计解释可能原因。**只能引用提供的字段值,不得编造**。

recon_id: {recon_id}
diff_type: {diff_type}
diff_amount: {diff_amount}
biz_keys: {biz_keys}
match_path: {match_path}
confidence: {confidence}

返回 JSON:
{{
  "explanation": "...",
  "confidence": 0.0~1.0,
  "cited_values": {{"diff_amount": "...", ...}}
}}
"""

EXPLAIN_SCHEMA = {
    "type": "object",
    "required": ["explanation", "confidence", "cited_values"],
    "properties": {
        "explanation": {"type": "string"},
        "confidence": {"type": "number"},
        "cited_values": {"type": "object"},
    },
}


class ExplainDiffTool(Tool):
    name = "explain_diff"
    description = "用 LLM 解释某条差异的可能原因(强制引用原始字段值,不得幻觉)。"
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

        prompt = EXPLAIN_PROMPT.format(
            recon_id=r.recon_id, diff_type=r.diff_type,
            diff_amount=r.diff_amount, biz_keys=r.biz_keys,
            match_path=r.match_path, confidence=r.confidence,
        )
        result = await get_llm().complete_json(
            [{"role": "user", "content": prompt}], EXPLAIN_SCHEMA,
        )
        return {
            "explanation": result.get("explanation", ""),
            "confidence": result.get("confidence", 0.0),
            "cited_values": result.get("cited_values", {}),
        }
