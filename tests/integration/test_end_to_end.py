import pytest
from sqlalchemy import select

from recon_agent.pipeline.graph import run_pipeline
from recon_agent.pipeline.state import ReconState
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.models import TriggerInfo
from recon_agent.shared.orm import AuditLog, ReconResult


@pytest.mark.asyncio
async def test_clean_100pct_match():
    s0 = ReconState(
        batch_id="it-clean-1",
        trigger=TriggerInfo(
            type="api",
            user="test",
            reason="",
            csv_biz_path="tests/integration/fixtures/clean_100pct_match/biz.csv",
            csv_fin_path="tests/integration/fixtures/clean_100pct_match/fin.csv",
        ),
    )
    final = await run_pipeline(s0)
    assert final.error is None
    assert len(final.matches) == 3
    assert len(final.classified) == 0

    async with SessionLocal() as s:
        rows = (
            await s.execute(
                select(ReconResult).where(ReconResult.batch_id == "it-clean-1")
            )
        ).scalars().all()
        assert len(rows) == 3
        statuses = {r.status for r in rows}
        assert statuses == {"matched"}


@pytest.mark.asyncio
async def test_mixed_six_diff_types():
    s0 = ReconState(
        batch_id="it-mixed-1",
        trigger=TriggerInfo(
            type="api",
            user="test",
            reason="",
            csv_biz_path="tests/integration/fixtures/mixed_six_diff_types/biz.csv",
            csv_fin_path="tests/integration/fixtures/mixed_six_diff_types/fin.csv",
        ),
    )
    final = await run_pipeline(s0)
    assert final.error is None

    types_seen = {c.type.value for c in final.classified}
    expected = {"TIMING", "CALIBER", "GRANULARITY", "SUBJECT", "MISSING", "AMOUNT"}
    assert expected.issubset(types_seen), f"missing types: {expected - types_seen}"


@pytest.mark.asyncio
async def test_large_amount_triggers_ask():
    """Run pipeline, then call PermissionEngine directly to verify the >= 10000
    matcher fires `ask` for a confirm_diff intent."""
    s0 = ReconState(
        batch_id="it-large-1",
        trigger=TriggerInfo(
            type="api",
            user="test",
            reason="",
            csv_biz_path="tests/integration/fixtures/large_amount_review/biz.csv",
            csv_fin_path="tests/integration/fixtures/large_amount_review/fin.csv",
        ),
    )
    await run_pipeline(s0)

    async with SessionLocal() as s:
        diff = (
            await s.execute(
                select(ReconResult)
                .where(ReconResult.batch_id == "it-large-1")
                .where(ReconResult.status == "diff")
            )
        ).scalars().first()
    assert diff is not None, "expected a diff row for ORD-BIG"

    from recon_agent.agent.app import _build_default_rules
    from recon_agent.agent.permissions import PermissionEngine

    eng = PermissionEngine(rules=_build_default_rules())
    perm = eng.check(
        "confirm_diff",
        {"recon_id": diff.recon_id, "amount": 15000, "note": "ok"},
        user={"id": "alice", "role": "accountant"},
    )
    assert perm.is_ask
    assert "主管" in perm.reason or "10000" in perm.reason or "万" in perm.reason


@pytest.mark.asyncio
async def test_llm_only_fallback_with_citation():
    """100 vs 93.5 -- both joined but bypasses every rule, so classify must fall
    through to the LLM (AMOUNT) branch and produce a non-null llm_citation."""
    s0 = ReconState(
        batch_id="it-llm-1",
        trigger=TriggerInfo(
            type="api",
            user="test",
            reason="",
            csv_biz_path="tests/integration/fixtures/llm_only_fallback/biz.csv",
            csv_fin_path="tests/integration/fixtures/llm_only_fallback/fin.csv",
        ),
    )
    final = await run_pipeline(s0)
    assert final.error is None

    amounts = [c for c in final.classified if c.type.value == "AMOUNT"]
    assert len(amounts) == 1, (
        f"expected exactly 1 AMOUNT classification, got {len(final.classified)} "
        f"classifications with types {[c.type.value for c in final.classified]}"
    )
    assert amounts[0].source == "llm"
    assert amounts[0].llm_citation is not None
    assert amounts[0].llm_citation  # not an empty dict


@pytest.mark.asyncio
async def test_partial_failure_into_error_sink():
    """biz.csv is missing the `currency` column. load -> ErrorInfo(node='load') ->
    error_sink writes an audit_log row with action='pipeline_error'."""
    s0 = ReconState(
        batch_id="it-fail-1",
        trigger=TriggerInfo(
            type="api",
            user="test",
            reason="",
            csv_biz_path="tests/integration/fixtures/partial_failure/biz.csv",
            csv_fin_path="tests/integration/fixtures/partial_failure/fin.csv",
        ),
    )
    final = await run_pipeline(s0)
    assert final.error is not None
    assert final.error.node == "load"

    async with SessionLocal() as s:
        audits = (
            await s.execute(
                select(AuditLog)
                .where(AuditLog.trace_id == "it-fail-1")
                .where(AuditLog.action == "pipeline_error")
            )
        ).scalars().all()
        assert len(audits) >= 1
