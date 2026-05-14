import pytest
from sqlalchemy import delete

from recon_agent.pipeline.graph import run_pipeline
from recon_agent.pipeline.state import ReconState
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.models import TriggerInfo
from recon_agent.shared.orm import ReconBatch, ReconResult


@pytest.fixture(autouse=True)
async def _cleanup_graph_batches():
    batch_ids = ["test-graph-1", "test-graph-2"]
    async with SessionLocal() as s:
        await s.execute(delete(ReconResult).where(ReconResult.batch_id.in_(batch_ids)))
        await s.execute(delete(ReconBatch).where(ReconBatch.batch_id.in_(batch_ids)))
        await s.commit()
    yield
    async with SessionLocal() as s:
        await s.execute(delete(ReconResult).where(ReconResult.batch_id.in_(batch_ids)))
        await s.execute(delete(ReconBatch).where(ReconBatch.batch_id.in_(batch_ids)))
        await s.commit()


@pytest.mark.asyncio
async def test_full_pipeline_happy_path():
    s0 = ReconState(
        batch_id="test-graph-1",
        trigger=TriggerInfo(
            type="api",
            user="alice",
            reason="t",
            csv_biz_path="tests/pipeline/data/biz_ok.csv",
            csv_fin_path="tests/pipeline/data/fin_ok.csv",
        ),
    )
    final = await run_pipeline(s0)
    assert final.error is None
    assert len(final.matches) == 2
    assert len(final.classified) == 0


@pytest.mark.asyncio
async def test_pipeline_stops_on_load_error():
    s0 = ReconState(
        batch_id="test-graph-2",
        trigger=TriggerInfo(
            type="api",
            user="alice",
            reason="t",
            csv_biz_path="tests/pipeline/data/biz_bad_schema.csv",
            csv_fin_path="tests/pipeline/data/fin_ok.csv",
        ),
    )
    final = await run_pipeline(s0)
    assert final.error is not None
    assert final.error.node == "load"
