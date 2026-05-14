import pytest
from datetime import datetime, timezone
from sqlalchemy import select, delete

from recon_agent.agent.tools.trigger_rerun import TriggerRerunTool
from recon_agent.agent.session import SessionState
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconBatch, AuditLog


BATCH_ID = "tr-1"
TRACE_ID = "rerun-trace"


async def _cleanup():
    async with SessionLocal() as s:
        # remove any rerun-tr-1-* batches from previous runs
        rerun_rows = (await s.execute(
            select(ReconBatch).where(ReconBatch.batch_id.like(f"rerun-{BATCH_ID}-%"))
        )).scalars().all()
        for r in rerun_rows:
            await s.delete(r)
        await s.execute(delete(AuditLog).where(AuditLog.trace_id == TRACE_ID))
        await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == BATCH_ID))
        await s.commit()


@pytest.fixture
async def setup_original_batch():
    await _cleanup()
    async with SessionLocal() as s:
        s.add(ReconBatch(
            batch_id=BATCH_ID, trigger_type="cron",
            started_at=datetime.now(timezone.utc),
            finished_at=datetime.now(timezone.utc),
            status="success",
            summary={"matches_count": 100, "diffs_count": 5, "diffs_by_type": {}},
            trigger_user="cron-system",
            trigger_reason="daily",
        ))
        await s.commit()
    yield
    await _cleanup()


@pytest.mark.asyncio
async def test_trigger_rerun_creates_new_batch(setup_original_batch, monkeypatch):
    # stub 实际跑批,避免依赖 CSV
    from recon_agent.agent.tools import trigger_rerun as tr

    async def fake_run(state):
        return state.replace()

    monkeypatch.setattr(tr, "run_pipeline", fake_run)

    sess = SessionState(
        session_id="s1", trace_id=TRACE_ID,
        user={"id": "alice", "role": "accountant"},
    )
    t = TriggerRerunTool()
    r = await t.call({"batch_id": BATCH_ID, "reason": "上游数据修正后重跑"}, session=sess)
    assert r["new_batch_id"].startswith(f"rerun-{BATCH_ID}")

    async with SessionLocal() as s:
        audits = (await s.execute(
            select(AuditLog).where(AuditLog.action == "trigger_rerun")
        )).scalars().all()
        assert any(a.target == BATCH_ID for a in audits)
