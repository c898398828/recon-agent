import pytest
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import select, delete

from recon_agent.agent.tools.confirm_diff import ConfirmDiffTool
from recon_agent.agent.session import SessionState
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconBatch, ReconResult, AuditLog


BATCH_ID = "cd-1"
TRACE_ID = "cd-1"
RECON_ID = "r-cd-1-small"


async def _cleanup():
    async with SessionLocal() as s:
        await s.execute(delete(AuditLog).where(AuditLog.trace_id == TRACE_ID))
        await s.execute(delete(ReconResult).where(ReconResult.batch_id == BATCH_ID))
        await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == BATCH_ID))
        await s.commit()


@pytest.fixture
async def setup_diff_small():
    await _cleanup()
    async with SessionLocal() as s:
        s.add(ReconBatch(
            batch_id=BATCH_ID, trigger_type="cron",
            started_at=datetime.now(timezone.utc),
            status="success", summary={},
        ))
        s.add(ReconResult(
            recon_id=RECON_ID, batch_id=BATCH_ID, trace_id=TRACE_ID,
            biz_keys=["ORD-S"], entry_ids=["f-s"],
            status="diff", diff_type="TIMING",
            diff_amount=Decimal("100"), confidence=1.0,
            match_path={},
        ))
        await s.commit()
    yield
    await _cleanup()


@pytest.mark.asyncio
async def test_confirm_diff_writes_status_and_audit(setup_diff_small):
    sess = SessionState(
        session_id="s1", trace_id=TRACE_ID,
        user={"id": "alice", "role": "accountant"},
    )
    t = ConfirmDiffTool()
    r = await t.call({"recon_id": RECON_ID, "note": "确认时点差"}, session=sess)
    assert r["status"] == "confirmed"

    async with SessionLocal() as s:
        row = (await s.execute(
            select(ReconResult).where(ReconResult.recon_id == RECON_ID)
        )).scalars().first()
        assert row.reviewed_by == "alice"
        audits = (await s.execute(
            select(AuditLog).where(AuditLog.target == RECON_ID)
        )).scalars().all()
        assert any(a.action == "confirm_diff" for a in audits)
