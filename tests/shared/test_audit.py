import pytest
from sqlalchemy import select, delete
from recon_agent.shared.audit import AuditLogger
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import AuditLog


@pytest.mark.asyncio
async def test_audit_writes_row():
    # clean any leftover rows from previous runs (unique-ish trace_id per test)
    async with SessionLocal() as s:
        await s.execute(delete(AuditLog).where(AuditLog.trace_id == "trace-test-1"))
        await s.commit()
    logger = AuditLogger()
    await logger.log(
        trace_id="trace-test-1", actor="user:alice",
        action="tool_call", target="r-1",
        payload={"tool": "confirm_diff"},
    )
    async with SessionLocal() as s:
        rows = (await s.execute(
            select(AuditLog).where(AuditLog.trace_id == "trace-test-1")
        )).scalars().all()
        assert len(rows) == 1
        assert rows[0].actor == "user:alice"
        assert rows[0].payload["tool"] == "confirm_diff"
