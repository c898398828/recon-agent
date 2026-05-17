"""完整异步审批闭环:会计 POST confirm(大额) → 202 + pending → 主管 GET approvals
→ POST decide(approved) → DB 写库 + audit_log。"""
import asyncio
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import delete, select
from recon_agent.shared.db import SessionLocal, engine
from recon_agent.shared.orm import AuditLog, PendingApproval, ReconBatch, ReconResult

_BATCH = "test-flow-batch"
_RID = "test-flow-r1"


def _seed():
    async def _go():
        await engine.dispose()
        async with SessionLocal() as s:
            await s.execute(delete(PendingApproval).where(PendingApproval.recon_id == _RID))
            await s.execute(delete(ReconResult).where(ReconResult.recon_id == _RID))
            await s.execute(delete(AuditLog).where(AuditLog.trace_id.like("test-flow-%")))
            await s.execute(delete(AuditLog).where(AuditLog.target == _RID))
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == _BATCH))
            await s.commit()
            now = datetime.now(timezone.utc)
            s.add(ReconBatch(batch_id=_BATCH, trigger_type="api",
                             started_at=now, finished_at=now, status="success"))
            s.add(ReconResult(recon_id=_RID, batch_id=_BATCH, trace_id=_BATCH,
                              biz_keys=["x"], entry_ids=["x"], status="diff",
                              diff_type="AMOUNT", diff_amount=Decimal("20000"),
                              confidence=0.5, match_path={}))
            await s.commit()
        await engine.dispose()
    asyncio.run(_go())


def _cleanup():
    async def _go():
        await engine.dispose()
        async with SessionLocal() as s:
            await s.execute(delete(PendingApproval).where(PendingApproval.recon_id == _RID))
            await s.execute(delete(ReconResult).where(ReconResult.recon_id == _RID))
            await s.execute(delete(AuditLog).where(AuditLog.trace_id.like("test-flow-%")))
            await s.execute(delete(AuditLog).where(AuditLog.target == _RID))
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == _BATCH))
            await s.commit()
        await engine.dispose()
    asyncio.run(_go())


def _audit_actions(rid):
    async def _go():
        await engine.dispose()
        async with SessionLocal() as s:
            rs = (await s.execute(
                select(AuditLog).where(AuditLog.target == rid)
            )).scalars().all()
            result = [a.action for a in rs]
        await engine.dispose()
        return result
    return asyncio.run(_go())


def test_full_async_approval_flow(seed_users, alice_token, bob_token):
    """会计提交 → 主管批准 → 实际执行 + audit 链完整。"""
    from fastapi.testclient import TestClient
    from recon_agent.agent.app import app
    _seed()
    try:
        # 用 context-manager TestClient,多次请求复用同一 portal loop
        with TestClient(app) as client:
            # 1. 会计提交大额确认
            r1 = client.post(f"/api/recon/{_RID}/confirm",
                             json={"amount": 20000, "note": "已与业务核对"},
                             headers={"Authorization": f"Bearer {alice_token}"})
            assert r1.status_code == 202
            approval_id = r1.json()["approval_id"]

            # 2. 主管 list 看到这条 pending
            r2 = client.get("/api/approvals?status=pending",
                            headers={"Authorization": f"Bearer {bob_token}"})
            assert r2.status_code == 200
            ids = [p["id"] for p in r2.json()]
            assert approval_id in ids

            # 3. 主管 approve
            r3 = client.post(f"/api/approvals/{approval_id}/decide",
                             json={"approved": True, "note": "审批通过"},
                             headers={"Authorization": f"Bearer {bob_token}"})
            assert r3.status_code == 200
            assert r3.json()["status"] == "approved"

        # 4. recon_result 应已被改为 confirmed,reviewed_by=bob
        async def _check():
            await engine.dispose()
            async with SessionLocal() as s:
                r = (await s.execute(select(ReconResult).where(ReconResult.recon_id == _RID))).scalars().first()
                result = (r.status, r.reviewed_by)
            await engine.dispose()
            return result
        st, by = asyncio.run(_check())
        assert st == "confirmed"
        assert by == "bob"

        # 5. audit_log 应有 confirm_diff 操作,actor=bob
        actions = _audit_actions(_RID)
        assert "confirm_diff" in actions

        # 6. pending_approval.status 已转 approved
        async def _pa():
            await engine.dispose()
            async with SessionLocal() as s:
                result = (await s.execute(
                    select(PendingApproval).where(PendingApproval.id == approval_id)
                )).scalars().first().status
            await engine.dispose()
            return result
        assert asyncio.run(_pa()) == "approved"
    finally:
        _cleanup()


def test_full_async_deny_flow(seed_users, alice_token, bob_token):
    """会计提交 → 主管 deny → recon 不变 + audit 无新增。"""
    from fastapi.testclient import TestClient
    from recon_agent.agent.app import app
    _seed()
    try:
        with TestClient(app) as client:
            r1 = client.post(f"/api/recon/{_RID}/confirm",
                             json={"amount": 20000},
                             headers={"Authorization": f"Bearer {alice_token}"})
            approval_id = r1.json()["approval_id"]

            r3 = client.post(f"/api/approvals/{approval_id}/decide",
                             json={"approved": False, "note": "金额可疑"},
                             headers={"Authorization": f"Bearer {bob_token}"})
            assert r3.status_code == 200
            assert r3.json()["status"] == "denied"

        async def _status():
            await engine.dispose()
            async with SessionLocal() as s:
                r = (await s.execute(select(ReconResult).where(ReconResult.recon_id == _RID))).scalars().first()
                result = r.status
            await engine.dispose()
            return result
        assert asyncio.run(_status()) == "diff"  # 仍是 diff

        # confirm_diff 不应在 audit 里(主管 deny,工具没跑)
        actions = _audit_actions(_RID)
        assert "confirm_diff" not in actions
    finally:
        _cleanup()
