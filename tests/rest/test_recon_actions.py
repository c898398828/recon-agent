import asyncio
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import delete, select
from recon_agent.shared.db import SessionLocal, engine
from recon_agent.shared.orm import AuditLog, PendingApproval, ReconBatch, ReconResult


_BATCH = "test-act-batch"
_R_SMALL = "test-act-small"
_R_LARGE = "test-act-large"


def _seed():
    async def _go():
        await engine.dispose()
        async with SessionLocal() as s:
            await s.execute(delete(ReconResult).where(ReconResult.batch_id == _BATCH))
            await s.execute(delete(AuditLog).where(AuditLog.trace_id == _BATCH))
            await s.execute(delete(PendingApproval).where(PendingApproval.recon_id.in_([_R_SMALL, _R_LARGE])))
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == _BATCH))
            await s.commit()
            now = datetime.now(timezone.utc)
            s.add(ReconBatch(batch_id=_BATCH, trigger_type="api",
                             started_at=now, finished_at=now, status="success"))
            s.add(ReconResult(recon_id=_R_SMALL, batch_id=_BATCH, trace_id=_BATCH,
                              biz_keys=["a"], entry_ids=["a"], status="diff",
                              diff_type="AMOUNT", diff_amount=Decimal("500"),
                              confidence=0.5, match_path={}))
            s.add(ReconResult(recon_id=_R_LARGE, batch_id=_BATCH, trace_id=_BATCH,
                              biz_keys=["b"], entry_ids=["b"], status="diff",
                              diff_type="AMOUNT", diff_amount=Decimal("15000"),
                              confidence=0.5, match_path={}))
            await s.commit()
        await engine.dispose()
    asyncio.run(_go())


def _cleanup():
    async def _go():
        await engine.dispose()
        async with SessionLocal() as s:
            await s.execute(delete(PendingApproval).where(PendingApproval.recon_id.in_([_R_SMALL, _R_LARGE])))
            await s.execute(delete(ReconResult).where(ReconResult.batch_id == _BATCH))
            await s.execute(delete(AuditLog).where(AuditLog.trace_id == _BATCH))
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == _BATCH))
            await s.commit()
        await engine.dispose()
    asyncio.run(_go())


def _get_recon_status(rid):
    async def _go():
        await engine.dispose()
        async with SessionLocal() as s:
            r = (await s.execute(select(ReconResult).where(ReconResult.recon_id == rid))).scalars().first()
            result = r.status if r else None
        await engine.dispose()
        return result
    return asyncio.run(_go())


def _count_pending(rid):
    async def _go():
        await engine.dispose()
        async with SessionLocal() as s:
            result = (await s.execute(
                select(PendingApproval).where(PendingApproval.recon_id == rid)
            )).scalars().all()
        await engine.dispose()
        return result
    return asyncio.run(_go())


def test_confirm_small_amount_executes_immediately(client, seed_users, alice_token):
    _seed()
    try:
        r = client.post(f"/api/recon/{_R_SMALL}/confirm", json={"amount": 500},
                        headers={"Authorization": f"Bearer {alice_token}"})
        assert r.status_code == 200
        assert r.json()["status"] == "executed"
        assert _get_recon_status(_R_SMALL) == "confirmed"
        assert len(_count_pending(_R_SMALL)) == 0
    finally:
        _cleanup()


def test_confirm_large_amount_creates_pending(client, seed_users, alice_token):
    _seed()
    try:
        r = client.post(f"/api/recon/{_R_LARGE}/confirm", json={"amount": 15000, "note": "test"},
                        headers={"Authorization": f"Bearer {alice_token}"})
        assert r.status_code == 202
        data = r.json()
        assert data["status"] == "pending_approval"
        assert "approval_id" in data
        # 大额未直接写库
        assert _get_recon_status(_R_LARGE) == "diff"
        # 但有 pending
        pas = _count_pending(_R_LARGE)
        assert len(pas) == 1
        assert pas[0].status == "pending"
    finally:
        _cleanup()


def test_confirm_requires_accountant_role(client, seed_users, bob_token):
    r = client.post(f"/api/recon/{_R_SMALL}/confirm", json={"amount": 500},
                    headers={"Authorization": f"Bearer {bob_token}"})
    assert r.status_code == 403


def test_confirm_no_auth(client):
    r = client.post(f"/api/recon/{_R_SMALL}/confirm", json={"amount": 500})
    assert r.status_code == 401
