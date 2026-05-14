import pytest
from sqlalchemy import delete, select

from recon_agent.shared.db import SessionLocal
from recon_agent.shared.llm import FakeLLMClient, reset_llm_for_test
from recon_agent.shared.orm import AuditLog, MapRule, ReconBatch, ReconResult


@pytest.fixture(autouse=True, scope="function")
async def seed_and_cleanup():
    """Per-test: ensure map_rule for 6001 exists; clean integration batches; stub LLM."""
    async with SessionLocal() as s:
        # Cleanup ANY previous integration batches (anything starting with it-)
        existing = (
            await s.execute(select(ReconBatch).where(ReconBatch.batch_id.like("it-%")))
        ).scalars().all()
        for b in existing:
            await s.execute(
                delete(ReconResult).where(ReconResult.batch_id == b.batch_id)
            )
            await s.execute(delete(AuditLog).where(AuditLog.trace_id == b.batch_id))
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == b.batch_id))
        # Also clean any orphaned audit_log rows with trace_id matching it-*
        await s.execute(delete(AuditLog).where(AuditLog.trace_id.like("it-%")))
        # Ensure 6001 map rule exists
        rule = (
            await s.execute(
                select(MapRule)
                .where(MapRule.subject_code == "6001")
                .where(MapRule.active.is_(True))
            )
        ).scalars().first()
        if rule is None:
            s.add(
                MapRule(
                    conditions={"biz_line": "*"},
                    subject_code="6001",
                    active=True,
                    approved_by="integration-seed",
                )
            )
        await s.commit()

    # Stub LLM so AMOUNT-type fallback returns deterministic JSON
    fake = FakeLLMClient(
        responses=[
            {
                "explanation": "fake llm: 无法解释的金额差异",
                "confidence": 0.5,
                "cited_values": {"biz_amount": "100", "fin_amount": "93"},
            }
        ]
        * 50
    )
    reset_llm_for_test(fake)

    yield

    # Cleanup again after test
    async with SessionLocal() as s:
        existing = (
            await s.execute(select(ReconBatch).where(ReconBatch.batch_id.like("it-%")))
        ).scalars().all()
        for b in existing:
            await s.execute(
                delete(ReconResult).where(ReconResult.batch_id == b.batch_id)
            )
            await s.execute(delete(AuditLog).where(AuditLog.trace_id == b.batch_id))
            await s.execute(delete(ReconBatch).where(ReconBatch.batch_id == b.batch_id))
        await s.execute(delete(AuditLog).where(AuditLog.trace_id.like("it-%")))
        await s.commit()
