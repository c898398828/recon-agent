import asyncio
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import delete, select
from recon_agent.shared.db import SessionLocal, engine
from recon_agent.shared.orm import AuditLog, PendingApproval, ReconBatch, ReconResult


_BATCH = "test-app-batch"
_RID = "test-app-r1"


def _seed():
    """Seed 一条 recon_result + 一条 pending_approval(amount=15000)。"""
    async def _go():
        await engine.dispose()
        async with SessionLocal() as s:
            await s.execute(delete(PendingApproval).where(PendingApproval.recon_id == _RID))
            await s.execute(delete(ReconResult).where(ReconResult.recon_id == _RID))
            await s.execute(delete(AuditLog).where(AuditLog.trace_id.like("test-app-%")))
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == _BATCH))
            await s.commit()
            now = datetime.now(timezone.utc)
            s.add(ReconBatch(batch_id=_BATCH, trigger_type="api",
                             started_at=now, finished_at=now, status="success"))
            s.add(ReconResult(recon_id=_RID, batch_id=_BATCH, trace_id=_BATCH,
                              biz_keys=["a"], entry_ids=["a"], status="diff",
                              diff_type="AMOUNT", diff_amount=Decimal("15000"),
                              confidence=0.5, match_path={}))
            await s.commit()
            pa = PendingApproval(
                id=uuid.uuid4(), recon_id=_RID, tool_name="confirm_diff",
                tool_input={"recon_id": _RID, "amount": 15000, "note": "test"},
                requested_by="alice", trace_id="test-app-trace", status="pending",
            )
            s.add(pa)
            await s.commit()
            pa_id = str(pa.id)
        await engine.dispose()
        return pa_id
    return asyncio.run(_go())


def _cleanup():
    async def _go():
        await engine.dispose()
        async with SessionLocal() as s:
            await s.execute(delete(PendingApproval).where(PendingApproval.recon_id == _RID))
            await s.execute(delete(ReconResult).where(ReconResult.recon_id == _RID))
            await s.execute(delete(AuditLog).where(AuditLog.trace_id.like("test-app-%")))
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == _BATCH))
            await s.commit()
        await engine.dispose()
    asyncio.run(_go())


def _recon_status():
    async def _go():
        await engine.dispose()
        async with SessionLocal() as s:
            r = (await s.execute(select(ReconResult).where(ReconResult.recon_id == _RID))).scalars().first()
            result = r.status if r else None
        await engine.dispose()
        return result
    return asyncio.run(_go())


def test_list_requires_supervisor(client, seed_users, alice_token):
    r = client.get("/api/approvals",
                   headers={"Authorization": f"Bearer {alice_token}"})
    assert r.status_code == 403


def test_list_supervisor_ok(client, seed_users, bob_token):
    _seed()
    try:
        r = client.get("/api/approvals?status=pending",
                       headers={"Authorization": f"Bearer {bob_token}"})
        assert r.status_code == 200
        rows = r.json()
        # 至少包含我们 seed 的那条
        assert any(p["recon_id"] == _RID for p in rows)
    finally:
        _cleanup()


def test_decide_approve_executes_tool(client, seed_users, bob_token):
    aid = _seed()
    try:
        r = client.post(f"/api/approvals/{aid}/decide",
                        json={"approved": True, "note": "经核对同意"},
                        headers={"Authorization": f"Bearer {bob_token}"})
        assert r.status_code == 200
        assert r.json()["status"] == "approved"
        # 验证工具确实执行(recon_result.status 从 diff → confirmed)
        assert _recon_status() == "confirmed"
    finally:
        _cleanup()


def test_decide_deny_does_not_execute(client, seed_users, bob_token):
    aid = _seed()
    try:
        r = client.post(f"/api/approvals/{aid}/decide",
                        json={"approved": False, "note": "不予批准"},
                        headers={"Authorization": f"Bearer {bob_token}"})
        assert r.status_code == 200
        assert r.json()["status"] == "denied"
        # recon 仍为 diff
        assert _recon_status() == "diff"
    finally:
        _cleanup()


def test_decide_already_handled_409(client, seed_users, bob_token):
    from fastapi.testclient import TestClient
    from recon_agent.agent.app import app
    aid = _seed()
    try:
        # 用 context-manager TestClient,两次 POST 复用同一 portal loop
        with TestClient(app) as c:
            # 第一次
            r1 = c.post(f"/api/approvals/{aid}/decide", json={"approved": True},
                        headers={"Authorization": f"Bearer {bob_token}"})
            assert r1.status_code == 200
            # 第二次:已 approved,再次 decide 应 409
            r2 = c.post(f"/api/approvals/{aid}/decide", json={"approved": True},
                        headers={"Authorization": f"Bearer {bob_token}"})
            assert r2.status_code == 409
    finally:
        _cleanup()


def test_decide_404(client, seed_users, bob_token):
    fake = uuid.uuid4()
    r = client.post(f"/api/approvals/{fake}/decide",
                    json={"approved": True},
                    headers={"Authorization": f"Bearer {bob_token}"})
    assert r.status_code == 404
