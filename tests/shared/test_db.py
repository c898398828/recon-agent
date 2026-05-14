import pytest
from sqlalchemy import select
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconBatch


@pytest.mark.asyncio
async def test_can_query_empty():
    async with SessionLocal() as s:
        result = await s.execute(select(ReconBatch).limit(1))
        assert result.scalars().first() is None
