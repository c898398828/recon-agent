from decimal import Decimal

import pytest
from sqlalchemy import delete, select

from recon_agent.pipeline.nodes.persist import persist
from recon_agent.pipeline.state import ReconState
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.models import (
    ClassifiedDiff,
    Diff,
    DiffType,
    Match,
    TriggerInfo,
)
from recon_agent.shared.orm import ReconBatch, ReconResult


@pytest.fixture(autouse=True)
async def _cleanup_persist_batch():
    """Clear any rows leaked from prior runs of this test."""
    batch_ids = ["test-persist-1"]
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
async def test_persist_writes_matches_and_diffs():
    s = ReconState(
        batch_id="test-persist-1",
        trigger=TriggerInfo(type="api", user="alice", reason="t"),
        matches=(
            Match(
                biz_keys=["ORD-1"],
                entry_ids=["f1"],
                match_path={"rule": "amount_equal_one_to_one"},
                biz_amount=Decimal("100"),
                fin_amount=Decimal("100"),
            ),
        ),
        classified=(
            ClassifiedDiff(
                recon_id="r-test-persist-1-biz-ORD-2",
                diff=Diff(biz_key="ORD-2", biz_amount=Decimal("100")),
                type=DiffType.MISSING,
                confidence=1.0,
                source="rule",
            ),
        ),
    )
    s2 = await persist(s)
    assert s2.error is None

    async with SessionLocal() as session:
        results = (
            await session.execute(
                select(ReconResult).where(ReconResult.batch_id == "test-persist-1")
            )
        ).scalars().all()
        assert len(results) == 2
        statuses = {r.status for r in results}
        assert statuses == {"matched", "diff"}

        batch = (
            await session.execute(
                select(ReconBatch).where(ReconBatch.batch_id == "test-persist-1")
            )
        ).scalars().first()
        assert batch is not None
        assert batch.status == "success"
