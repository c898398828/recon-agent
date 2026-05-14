import pytest
from sqlalchemy import select
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconBatch


@pytest.mark.asyncio
async def test_can_query_returns_none_for_unknown_id():
    """验证查询连通性,不依赖表状态(避免被 demo 残留数据污染)。"""
    async with SessionLocal() as s:
        result = await s.execute(
            select(ReconBatch).where(
                ReconBatch.batch_id == "definitely-does-not-exist-test-can-query"
            )
        )
        assert result.scalars().first() is None
