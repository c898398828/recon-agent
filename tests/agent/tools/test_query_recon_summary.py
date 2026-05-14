import pytest
from datetime import datetime, timezone
from sqlalchemy import delete

from recon_agent.agent.tools.query_recon_summary import QueryReconSummaryTool
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconBatch, ReconResult


BATCH_ID = "qrs-1"


async def _cleanup():
    async with SessionLocal() as s:
        await s.execute(delete(ReconResult).where(ReconResult.batch_id == BATCH_ID))
        await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == BATCH_ID))
        await s.commit()


@pytest.fixture
async def setup_batch():
    await _cleanup()
    async with SessionLocal() as s:
        s.add(ReconBatch(
            batch_id=BATCH_ID, trigger_type="cron",
            started_at=datetime.now(timezone.utc),
            finished_at=datetime.now(timezone.utc),
            status="success",
            summary={
                "matches_count": 100,
                "diffs_count": 5,
                "diffs_by_type": {"TIMING": 3, "AMOUNT": 2},
            },
        ))
        await s.commit()
    yield BATCH_ID
    await _cleanup()


@pytest.mark.asyncio
async def test_query_summary_by_id(setup_batch):
    t = QueryReconSummaryTool()
    r = await t.call({"batch_id": BATCH_ID}, session=None)
    assert r["batch_id"] == BATCH_ID
    assert r["matches_count"] == 100
    assert r["match_rate"] == pytest.approx(100 / 105)


@pytest.mark.asyncio
async def test_query_summary_default_latest(setup_batch):
    t = QueryReconSummaryTool()
    r = await t.call({}, session=None)
    # The most recent successful batch should be returned (at minimum, must exist).
    assert r is not None
    assert "batch_id" in r
