from sqlalchemy import select, desc
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconBatch, AuditLog
from .session import SessionState

SYSTEM_TEMPLATE = """你是内部对账 Agent。当前会话上下文:
- 用户: {user_name} ({user_role})
- 当前批次: batch_id={batch_id}, 状态={batch_status}
- 摘要: {summary}
- 差异分布: {diffs}
- 最近 5 条复核操作:
{recent_actions}

规则:
1. 你只能通过工具操作数据,不得编造字段值。
2. 引用差异时必须给出 recon_id。
3. 不要主动写库,所有写操作都通过工具。
4. 涉及金额时使用 Decimal,不要做浮点运算。
"""


async def build_system_prompt(session: SessionState) -> str:
    async with SessionLocal() as s:
        if session.current_batch_id:
            stmt = select(ReconBatch).where(ReconBatch.batch_id == session.current_batch_id)
        else:
            stmt = (
                select(ReconBatch)
                .where(ReconBatch.status == "success")
                .order_by(desc(ReconBatch.finished_at))
                .limit(1)
            )
        batch = (await s.execute(stmt)).scalars().first()

        recent = (
            await s.execute(select(AuditLog).order_by(desc(AuditLog.ts)).limit(5))
        ).scalars().all()
        recent_lines = "\n".join(
            f"  - {r.ts} {r.actor} {r.action} {r.target or ''}" for r in recent
        ) or "  (无)"

    summary = batch.summary or {} if batch else {}
    return SYSTEM_TEMPLATE.format(
        user_name=session.user.get("name", "?"),
        user_role=session.user.get("role", "?"),
        batch_id=batch.batch_id if batch else "(none)",
        batch_status=batch.status if batch else "(none)",
        summary=f"匹配 {summary.get('matches_count', 0)}, 差异 {summary.get('diffs_count', 0)}",
        diffs=summary.get("diffs_by_type", {}),
        recent_actions=recent_lines,
    )
