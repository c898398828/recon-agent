import pytest
from sqlalchemy import select

from recon_agent.pipeline.graph import run_pipeline
from recon_agent.pipeline.state import ReconState
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.models import TriggerInfo
from recon_agent.shared.orm import AuditLog, ReconResult


@pytest.mark.asyncio
async def test_clean_100pct_match():
    s0 = ReconState(
        batch_id="it-clean-1",
        trigger=TriggerInfo(
            type="api",
            user="test",
            reason="",
            csv_biz_path="tests/integration/fixtures/clean_100pct_match/biz.csv",
            csv_fin_path="tests/integration/fixtures/clean_100pct_match/fin.csv",
        ),
    )
    final = await run_pipeline(s0)
    assert final.error is None
    assert len(final.matches) == 3
    assert len(final.classified) == 0

    async with SessionLocal() as s:
        rows = (
            await s.execute(
                select(ReconResult).where(ReconResult.batch_id == "it-clean-1")
            )
        ).scalars().all()
        assert len(rows) == 3
        statuses = {r.status for r in rows}
        assert statuses == {"matched"}


@pytest.mark.asyncio
async def test_mixed_six_diff_types():
    s0 = ReconState(
        batch_id="it-mixed-1",
        trigger=TriggerInfo(
            type="api",
            user="test",
            reason="",
            csv_biz_path="tests/integration/fixtures/mixed_six_diff_types/biz.csv",
            csv_fin_path="tests/integration/fixtures/mixed_six_diff_types/fin.csv",
        ),
    )
    final = await run_pipeline(s0)
    assert final.error is None

    types_seen = {c.type.value for c in final.classified}
    expected = {"TIMING", "CALIBER", "GRANULARITY", "SUBJECT", "MISSING", "AMOUNT"}
    assert expected.issubset(types_seen), f"missing types: {expected - types_seen}"
