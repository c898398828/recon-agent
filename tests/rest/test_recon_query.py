import asyncio
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import delete
from recon_agent.shared.db import SessionLocal, engine
from recon_agent.shared.orm import ReconBatch, ReconResult


def _seed():
    async def _go():
        await engine.dispose()
        async with SessionLocal() as s:
            await s.execute(delete(ReconResult).where(ReconResult.recon_id.like("test-r%")))
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == "test-rq"))
            await s.commit()
            now = datetime.now(timezone.utc)
            s.add(ReconBatch(
                batch_id="test-rq", trigger_type="api",
                started_at=now, finished_at=now, status="success",
                summary={"matches_count": 0, "diffs_count": 3},
            ))
            s.add_all([
                ReconResult(recon_id="test-r1", batch_id="test-rq", trace_id="test-rq",
                            biz_keys=["A"], entry_ids=["a"], status="diff",
                            diff_type="AMOUNT", diff_amount=Decimal("100"),
                            confidence=0.5, match_path={}),
                ReconResult(recon_id="test-r2", batch_id="test-rq", trace_id="test-rq",
                            biz_keys=["B"], entry_ids=["b"], status="diff",
                            diff_type="TIMING", diff_amount=None,
                            confidence=0.7, match_path={}),
                ReconResult(recon_id="test-r3", batch_id="test-rq", trace_id="test-rq",
                            biz_keys=["C"], entry_ids=["c"], status="confirmed",
                            diff_type="AMOUNT", diff_amount=Decimal("50"),
                            confidence=0.9, match_path={}),
            ])
            await s.commit()
        await engine.dispose()
    asyncio.run(_go())


def _cleanup():
    async def _go():
        await engine.dispose()
        async with SessionLocal() as s:
            await s.execute(delete(ReconResult).where(ReconResult.recon_id.like("test-r%")))
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == "test-rq"))
            await s.commit()
        await engine.dispose()
    asyncio.run(_go())


def test_list_no_filter(client, seed_users, alice_token):
    _seed()
    try:
        r = client.get("/api/recon?batch_id=test-rq",
                       headers={"Authorization": f"Bearer {alice_token}"})
        assert r.status_code == 200
        data = r.json()
        assert data["total"] == 3
    finally:
        _cleanup()


def test_list_filter_status_diff(client, seed_users, alice_token):
    _seed()
    try:
        r = client.get("/api/recon?batch_id=test-rq&status=diff",
                       headers={"Authorization": f"Bearer {alice_token}"})
        assert r.status_code == 200
        assert r.json()["total"] == 2
    finally:
        _cleanup()


def test_list_filter_type(client, seed_users, alice_token):
    _seed()
    try:
        r = client.get("/api/recon?batch_id=test-rq&type=AMOUNT",
                       headers={"Authorization": f"Bearer {alice_token}"})
        assert r.json()["total"] == 2
    finally:
        _cleanup()


def test_recon_detail(client, seed_users, alice_token):
    _seed()
    try:
        r = client.get("/api/recon/test-r1",
                       headers={"Authorization": f"Bearer {alice_token}"})
        assert r.status_code == 200
        assert r.json()["diff_type"] == "AMOUNT"
    finally:
        _cleanup()


def test_recon_detail_404(client, seed_users, alice_token):
    r = client.get("/api/recon/nonexistent",
                   headers={"Authorization": f"Bearer {alice_token}"})
    assert r.status_code == 404
