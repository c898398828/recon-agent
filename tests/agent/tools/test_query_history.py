import pytest
from datetime import datetime, timezone
from sqlalchemy import delete

from recon_agent.agent.tools.query_history import QueryHistoryTool
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import DiffHistory, ReconResult, ReconBatch


BATCH_ID = "qh-1"
HIST_ID = "r-old-1"


async def _cleanup():
    async with SessionLocal() as s:
        await s.execute(delete(DiffHistory).where(DiffHistory.recon_id == HIST_ID))
        await s.execute(delete(ReconResult).where(ReconResult.batch_id == BATCH_ID))
        await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == BATCH_ID))
        await s.commit()


@pytest.fixture
async def setup_history():
    await _cleanup()
    async with SessionLocal() as s:
        s.add(ReconBatch(
            batch_id=BATCH_ID, trigger_type="cron",
            started_at=datetime.now(timezone.utc),
            status="success", summary={},
        ))
        s.add(ReconResult(
            recon_id="r-qh-1-001", batch_id=BATCH_ID, trace_id="qh-1",
            biz_keys=["ORD-X"], entry_ids=["f1"],
            status="diff", diff_type="AMOUNT", diff_amount=7, confidence=0.6,
            match_path={"source": "llm"},
        ))
        s.add(DiffHistory(
            recon_id=HIST_ID,
            embedding=[0.1] * 1024,
            diff_type="AMOUNT",
            resolution="人工确认优惠券导致",
        ))
        await s.commit()
    yield
    await _cleanup()


@pytest.mark.asyncio
async def test_query_history_returns_similar(setup_history, monkeypatch):
    # stub embedding 计算返回与历史相同向量,确保命中
    from recon_agent.agent.tools import query_history as qh

    async def fake_embed(text):
        return [0.1] * 1024

    monkeypatch.setattr(qh, "_embed", fake_embed)

    t = QueryHistoryTool()
    r = await t.call({"recon_id": "r-qh-1-001", "top_k": 3}, session=None)
    assert len(r["similar"]) >= 1
    assert r["similar"][0]["recon_id"] == HIST_ID
