import pytest
from datetime import datetime, timezone
from recon_agent.agent.session import SessionState
from recon_agent.agent.context import build_system_prompt
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconBatch


@pytest.mark.asyncio
async def test_system_prompt_includes_batch_summary():
    async with SessionLocal() as s:
        s.add(ReconBatch(
            batch_id="ctx-test-1", trigger_type="cron",
            started_at=datetime.now(timezone.utc),
            status="success",
            summary={"matches_count": 100, "diffs_count": 5,
                     "diffs_by_type": {"TIMING": 3, "AMOUNT": 2}},
        ))
        await s.commit()

    session = SessionState(
        session_id="s1", trace_id="ctx-test-1",
        user={"id": "alice", "role": "accountant", "name": "Alice"},
        history=[],
        current_batch_id="ctx-test-1",
    )
    prompt = await build_system_prompt(session)
    assert "alice" in prompt.lower()
    assert "100" in prompt  # matches count
    assert "TIMING" in prompt
