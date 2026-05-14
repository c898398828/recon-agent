import pytest
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import delete

from recon_agent.agent.tools.replay_match_path import ReplayMatchPathTool
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconBatch, ReconResult, AuditLog


BATCH_ID = "rmp-1"
TRACE_ID = "rmp-1"


async def _cleanup():
    async with SessionLocal() as s:
        await s.execute(delete(AuditLog).where(AuditLog.trace_id == TRACE_ID))
        await s.execute(delete(ReconResult).where(ReconResult.batch_id == BATCH_ID))
        await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == BATCH_ID))
        await s.commit()


@pytest.fixture
async def setup_data():
    await _cleanup()
    async with SessionLocal() as s:
        s.add(ReconBatch(
            batch_id=BATCH_ID, trigger_type="cron",
            started_at=datetime.now(timezone.utc),
            status="success", summary={},
        ))
        s.add(ReconResult(
            recon_id="r-rmp-1-001", batch_id=BATCH_ID, trace_id=TRACE_ID,
            biz_keys=["ORD-1"], entry_ids=["f1"],
            status="diff", diff_type="TIMING",
            diff_amount=Decimal("0"), confidence=1.0,
            match_path={"rule": "amount_equal_one_to_one", "tolerance": "0.02"},
        ))
        s.add(AuditLog(
            trace_id=TRACE_ID, actor="system",
            action="rule_hit",
            target="r-rmp-1-001",
            payload={"rule": "TIMING", "target": "r-rmp-1-001"},
        ))
        await s.commit()
    yield
    await _cleanup()


@pytest.mark.asyncio
async def test_replay_returns_match_path_and_audit(setup_data):
    t = ReplayMatchPathTool()
    r = await t.call({"recon_id": "r-rmp-1-001"}, session=None)
    assert r["match_path"]["rule"] == "amount_equal_one_to_one"
    assert any(a["action"] == "rule_hit" for a in r["audit_trail"])
