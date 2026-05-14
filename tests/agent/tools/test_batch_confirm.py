import pytest
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import select, delete

from recon_agent.agent.tools.batch_confirm import BatchConfirmTool
from recon_agent.agent.session import SessionState
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconBatch, ReconResult, AuditLog


BATCH_ID = "bc-1"
TRACE_ID = "bc-1"


async def _cleanup():
    async with SessionLocal() as s:
        await s.execute(delete(AuditLog).where(AuditLog.trace_id == TRACE_ID))
        await s.execute(delete(ReconResult).where(ReconResult.batch_id == BATCH_ID))
        await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == BATCH_ID))
        await s.commit()


@pytest.fixture
async def setup_diffs():
    await _cleanup()
    async with SessionLocal() as s:
        s.add(ReconBatch(
            batch_id=BATCH_ID, trigger_type="cron",
            started_at=datetime.now(timezone.utc),
            status="success", summary={},
        ))
        for i in range(5):
            s.add(ReconResult(
                recon_id=f"r-bc-1-{i:03d}", batch_id=BATCH_ID, trace_id=TRACE_ID,
                biz_keys=[f"ORD-{i}"], entry_ids=[f"f{i}"],
                status="diff", diff_type="TIMING",
                diff_amount=Decimal("10"), confidence=1.0,
                match_path={},
            ))
        await s.commit()
    yield
    await _cleanup()


@pytest.mark.asyncio
async def test_batch_confirm_by_filter(setup_diffs):
    sess = SessionState(
        session_id="s1", trace_id=TRACE_ID,
        user={"id": "alice", "role": "accountant"},
    )
    t = BatchConfirmTool()
    r = await t.call({
        "filter": {"batch_id": BATCH_ID, "diff_type": "TIMING"},
        "max_count": 3,
    }, session=sess)
    assert r["confirmed_count"] == 3

    async with SessionLocal() as s:
        confirmed = (await s.execute(
            select(ReconResult)
            .where(ReconResult.batch_id == BATCH_ID)
            .where(ReconResult.status == "confirmed")
        )).scalars().all()
        assert len(confirmed) == 3
