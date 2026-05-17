import uuid
import pytest
from sqlalchemy import select, delete
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import User, PendingApproval


@pytest.mark.asyncio
async def test_user_round_trip():
    async with SessionLocal() as s:
        u = User(id="testu", name="Test User", role="accountant", password_hash="x")
        s.add(u)
        await s.commit()
        got = (await s.execute(select(User).where(User.id == "testu"))).scalars().first()
        assert got is not None
        assert got.role == "accountant"
        await s.delete(got)
        await s.commit()


@pytest.mark.asyncio
async def test_pending_approval_round_trip():
    async with SessionLocal() as s:
        s.add(User(id="alice_test", name="Alice", role="accountant", password_hash="x"))
        await s.commit()

        pa = PendingApproval(
            tool_name="confirm_diff",
            tool_input={"recon_id": "x", "amount": 15000},
            requested_by="alice_test",
            trace_id="trace-1",
        )
        s.add(pa)
        await s.commit()
        assert isinstance(pa.id, uuid.UUID)

        got = (await s.execute(
            select(PendingApproval).where(PendingApproval.id == pa.id)
        )).scalars().first()
        assert got is not None
        assert got.status == "pending"
        assert got.tool_input["amount"] == 15000

        # cleanup
        await s.delete(got)
        await s.execute(delete(User).where(User.id == "alice_test"))
        await s.commit()
