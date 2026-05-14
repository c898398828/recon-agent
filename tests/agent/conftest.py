"""Agent-test fixtures: clean known batch_ids between runs to avoid PK collision."""
import pytest
from sqlalchemy import delete
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconBatch

# Known fixed batch_ids used by tests/agent/*. Add new ones here as tests grow.
_AGENT_TEST_BATCH_IDS = ("ctx-test-1",)


async def _cleanup_agent_batches() -> None:
    async with SessionLocal() as s:
        await s.execute(
            delete(ReconBatch).where(ReconBatch.batch_id.in_(_AGENT_TEST_BATCH_IDS))
        )
        await s.commit()


@pytest.fixture(autouse=True)
async def _agent_db_cleanup():
    await _cleanup_agent_batches()
    yield
    await _cleanup_agent_batches()
