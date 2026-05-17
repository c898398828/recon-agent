import asyncio
from datetime import datetime, timezone

from sqlalchemy import delete
from recon_agent.shared.db import SessionLocal, engine
from recon_agent.shared.orm import ReconBatch


def _seed_batches():
    async def _go():
        await engine.dispose()
        async with SessionLocal() as s:
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id.like("test-b%")))
            await s.commit()
            now = datetime.now(timezone.utc)
            for i, status in enumerate(["success", "success", "failed"]):
                s.add(ReconBatch(
                    batch_id=f"test-b{i}", trigger_type="api",
                    started_at=now, finished_at=now,
                    status=status, summary={"matches_count": 10 * i, "diffs_count": i},
                ))
            await s.commit()
        await engine.dispose()
    asyncio.run(_go())


def _cleanup():
    async def _go():
        await engine.dispose()
        async with SessionLocal() as s:
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id.like("test-b%")))
            await s.commit()
        await engine.dispose()
    asyncio.run(_go())


def test_list_batches_requires_auth(client):
    r = client.get("/api/batches")
    assert r.status_code == 401


def test_list_batches(client, seed_users, alice_token):
    _seed_batches()
    try:
        r = client.get("/api/batches?limit=10",
                       headers={"Authorization": f"Bearer {alice_token}"})
        assert r.status_code == 200
        rows = r.json()
        # 至少包含我们 seed 的 3 个
        ids = [row["batch_id"] for row in rows]
        assert "test-b0" in ids
        assert "test-b1" in ids
        assert "test-b2" in ids
    finally:
        _cleanup()


def test_get_batch_404(client, seed_users, alice_token):
    r = client.get("/api/batches/no-such-batch",
                   headers={"Authorization": f"Bearer {alice_token}"})
    assert r.status_code == 404


def test_get_batch_detail(client, seed_users, alice_token):
    _seed_batches()
    try:
        r = client.get("/api/batches/test-b1",
                       headers={"Authorization": f"Bearer {alice_token}"})
        assert r.status_code == 200
        data = r.json()
        assert data["batch_id"] == "test-b1"
        assert data["summary"]["diffs_count"] == 1
    finally:
        _cleanup()
