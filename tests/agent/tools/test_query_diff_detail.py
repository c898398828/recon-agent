import pytest
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import delete

from recon_agent.agent.tools.query_diff_detail import QueryDiffDetailTool
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconBatch, ReconResult


BATCH_ID = "qdd-1"


async def _cleanup():
    async with SessionLocal() as s:
        await s.execute(delete(ReconResult).where(ReconResult.batch_id == BATCH_ID))
        await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == BATCH_ID))
        await s.commit()


@pytest.fixture
async def setup_diff():
    await _cleanup()
    async with SessionLocal() as s:
        s.add(ReconBatch(
            batch_id=BATCH_ID, trigger_type="cron",
            started_at=datetime.now(timezone.utc),
            status="success", summary={},
        ))
        s.add(ReconResult(
            recon_id="r-qdd-1-001", batch_id=BATCH_ID, trace_id="qdd-1",
            biz_keys=["ORD-1"], entry_ids=["f1"],
            status="diff", diff_type="AMOUNT",
            diff_amount=Decimal("7.00"), confidence=0.6,
            match_path={"source": "llm", "note": "金额差异"},
        ))
        await s.commit()
    yield
    await _cleanup()


@pytest.mark.asyncio
async def test_query_diff_by_recon_id(setup_diff):
    t = QueryDiffDetailTool()
    r = await t.call({"recon_id": "r-qdd-1-001"}, session=None)
    assert r["recon_id"] == "r-qdd-1-001"
    assert r["diff_type"] == "AMOUNT"
    assert r["confidence"] == 0.6
    assert r["diff_amount"] == 7.0
