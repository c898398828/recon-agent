import pytest
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import delete

from recon_agent.agent.tools.explain_diff import ExplainDiffTool
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconBatch, ReconResult
from recon_agent.shared.llm import FakeLLMClient, reset_llm_for_test


BATCH_ID = "exd-1"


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
            recon_id="r-exd-1-001", batch_id=BATCH_ID, trace_id="exd-1",
            biz_keys=["ORD-1"], entry_ids=["f1"],
            status="diff", diff_type="AMOUNT",
            diff_amount=Decimal("7"), confidence=0.6,
            match_path={"source": "llm"},
        ))
        await s.commit()
    yield
    await _cleanup()


@pytest.mark.asyncio
async def test_explain_diff_returns_natural_language(setup_diff):
    fake = FakeLLMClient(responses=[{
        "explanation": "金额相差 7 元,可能是优惠券抵扣未入业务侧",
        "confidence": 0.7,
        "cited_values": {"diff_amount": "7"},
    }])
    reset_llm_for_test(fake)

    t = ExplainDiffTool()
    r = await t.call({"recon_id": "r-exd-1-001"}, session=None)
    assert "优惠券" in r["explanation"]
    assert r["cited_values"]["diff_amount"] == "7"
