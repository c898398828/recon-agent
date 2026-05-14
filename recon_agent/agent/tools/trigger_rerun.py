import uuid
from sqlalchemy import select
from recon_agent.agent.tool import Tool
from recon_agent.pipeline.graph import run_pipeline
from recon_agent.pipeline.state import ReconState
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconBatch
from recon_agent.shared.models import TriggerInfo
from recon_agent.shared.audit import audit


class TriggerRerunTool(Tool):
    name = "trigger_rerun"
    description = (
        "用原批次的输入参数重跑对账。会创建新 batch_id,旧批次保留。"
        "强制需要主管审批。"
    )
    input_schema = {
        "type": "object",
        "properties": {
            "batch_id": {"type": "string"},
            "reason": {"type": "string"},
        },
        "required": ["batch_id", "reason"],
    }
    permission_level = "L2"

    async def call(self, input: dict, session) -> dict:
        async with SessionLocal() as s:
            original = (await s.execute(
                select(ReconBatch).where(ReconBatch.batch_id == input["batch_id"])
            )).scalars().first()
            if not original:
                return {"error": "original batch not found"}

        new_batch_id = f"rerun-{input['batch_id']}-{uuid.uuid4().hex[:6]}"
        new_state = ReconState(
            batch_id=new_batch_id,
            trigger=TriggerInfo(
                type="agent_rerun",
                user=session.user["id"],
                reason=input["reason"],
                # NOTE: MVP 阶段重跑共用原 CSV 路径;真实环境需要持久化 trigger 参数
                csv_biz_path=None, csv_fin_path=None,
            ),
        )

        await audit.log(
            trace_id=session.trace_id,
            actor=f"user:{session.user['id']}",
            action="trigger_rerun",
            target=input["batch_id"],
            payload={"new_batch_id": new_batch_id, "reason": input["reason"]},
        )

        # 异步触发跑批 — MVP 同步等结果,后续可以改 background task
        await run_pipeline(new_state)

        return {"new_batch_id": new_batch_id, "status": "submitted"}
