import pytest
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import select, delete

from recon_agent.agent.tools.reject_classification import RejectClassificationTool
from recon_agent.agent.session import SessionState
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconBatch, ReconResult, AuditLog


BATCH_ID = "rc-1"
TRACE_ID = "rc-1"
RECON_ID = "r-rc-1-001"


async def _cleanup():
    async with SessionLocal() as s:
        await s.execute(delete(AuditLog).where(AuditLog.trace_id == TRACE_ID))
        await s.execute(delete(ReconResult).where(ReconResult.batch_id == BATCH_ID))
        await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == BATCH_ID))
        await s.commit()


@pytest.fixture
async def setup():
    await _cleanup()
    async with SessionLocal() as s:
        s.add(ReconBatch(
            batch_id=BATCH_ID, trigger_type="cron",
            started_at=datetime.now(timezone.utc),
            status="success", summary={},
        ))
        s.add(ReconResult(
            recon_id=RECON_ID, batch_id=BATCH_ID, trace_id=TRACE_ID,
            biz_keys=["ORD-1"], entry_ids=["f1"],
            status="diff", diff_type="AMOUNT", confidence=0.7,
            diff_amount=Decimal("5"), match_path={"source": "llm"},
        ))
        await s.commit()
    yield
    await _cleanup()


@pytest.mark.asyncio
async def test_reject_resets_status_to_pending(setup):
    sess = SessionState(
        session_id="s1", trace_id=TRACE_ID,
        user={"id": "bob", "role": "accountant"},
    )
    t = RejectClassificationTool()
    r = await t.call(
        {"recon_id": RECON_ID, "reason": "LLM 归因不准,需人工"},
        session=sess,
    )
    assert r["status"] == "pending_manual"

    async with SessionLocal() as s:
        row = (await s.execute(
            select(ReconResult).where(ReconResult.recon_id == RECON_ID)
        )).scalars().first()
        assert row.status == "pending_manual"
        audits = (await s.execute(
            select(AuditLog).where(AuditLog.target == RECON_ID)
        )).scalars().all()
        assert any(a.action == "reject_classification" for a in audits)
