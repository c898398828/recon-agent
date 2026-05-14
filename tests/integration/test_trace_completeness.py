import pytest
from sqlalchemy import select

from recon_agent.pipeline.graph import run_pipeline
from recon_agent.pipeline.state import ReconState
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.models import TriggerInfo
from recon_agent.shared.orm import AuditLog, ReconBatch, ReconResult


@pytest.mark.asyncio
async def test_trace_completeness_for_any_recon_id():
    """Re-run the mixed fixture; every recon_result row must have a matching
    recon_batch and an audit_log with action='pipeline_complete' on its trace_id."""
    s0 = ReconState(
        batch_id="it-trace-1",
        trigger=TriggerInfo(
            type="api",
            user="test",
            reason="",
            csv_biz_path="tests/integration/fixtures/mixed_six_diff_types/biz.csv",
            csv_fin_path="tests/integration/fixtures/mixed_six_diff_types/fin.csv",
        ),
    )
    await run_pipeline(s0)

    async with SessionLocal() as s:
        results = (
            await s.execute(
                select(ReconResult).where(ReconResult.batch_id == "it-trace-1")
            )
        ).scalars().all()
        assert len(results) > 0

        for r in results:
            assert r.trace_id == r.batch_id == "it-trace-1"
            batch = (
                await s.execute(
                    select(ReconBatch).where(ReconBatch.batch_id == r.batch_id)
                )
            ).scalars().first()
            assert batch is not None, f"recon_batch missing for {r.batch_id}"
            audits = (
                await s.execute(
                    select(AuditLog).where(AuditLog.trace_id == r.trace_id)
                )
            ).scalars().all()
            actions = {a.action for a in audits}
            assert "pipeline_complete" in actions, (
                f"audit_log missing pipeline_complete for trace_id={r.trace_id}; "
                f"saw actions={actions}"
            )
