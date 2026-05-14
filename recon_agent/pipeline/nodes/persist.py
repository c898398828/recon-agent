from datetime import datetime, timezone

from recon_agent.pipeline.retry import with_retry
from recon_agent.pipeline.state import ReconState
from recon_agent.shared.audit import audit
from recon_agent.shared.db import SessionLocal
from recon_agent.shared.orm import ReconBatch, ReconResult


@with_retry(max_attempts=3, base_delay=1.0)
async def persist(state: ReconState) -> ReconState:
    async with SessionLocal() as s:
        # 1. recon_batch row
        batch = ReconBatch(
            batch_id=state.batch_id,
            trigger_type=state.trigger.type,
            trigger_user=state.trigger.user,
            trigger_reason=state.trigger.reason,
            started_at=datetime.now(timezone.utc),
            finished_at=datetime.now(timezone.utc),
            status="success" if state.error is None else "failed",
            summary={
                "matches_count": len(state.matches),
                "diffs_count": len(state.classified),
                "diffs_by_type": _count_by_type(state),
            },
            error=None
            if state.error is None
            else {"node": state.error.node, "message": state.error.message},
        )
        s.add(batch)

        # 2. recon_result rows - matches
        for i, m in enumerate(state.matches):
            s.add(
                ReconResult(
                    recon_id=f"r-{state.batch_id}-m-{i:06d}",
                    batch_id=state.batch_id,
                    trace_id=state.batch_id,
                    biz_keys=m.biz_keys,
                    entry_ids=m.entry_ids,
                    status="matched",
                    diff_type=None,
                    diff_amount=0,
                    confidence=1.0,
                    match_path=m.match_path,
                )
            )

        # 3. recon_result rows - classified diffs
        for c in state.classified:
            s.add(
                ReconResult(
                    recon_id=c.recon_id,
                    batch_id=state.batch_id,
                    trace_id=state.batch_id,
                    biz_keys=[c.diff.biz_key] if c.diff.biz_key else [],
                    entry_ids=list(c.diff.entry_ids),
                    status="diff",
                    diff_type=c.type.value,
                    diff_amount=_compute_diff_amount(c.diff),
                    confidence=c.confidence,
                    match_path={
                        "source": c.source,
                        "llm_citation": c.llm_citation,
                        "note": c.note,
                    },
                )
            )

        await s.commit()

    await audit.log(
        trace_id=state.batch_id,
        actor="system",
        action="pipeline_complete",
        target=state.batch_id,
        payload={
            "matches": len(state.matches),
            "diffs": len(state.classified),
        },
    )
    return state


def _count_by_type(state: ReconState) -> dict:
    counts: dict[str, int] = {}
    for c in state.classified:
        counts[c.type.value] = counts.get(c.type.value, 0) + 1
    return counts


def _compute_diff_amount(d) -> float:
    if d.biz_amount is not None and d.fin_amount is not None:
        return float(abs(d.biz_amount - d.fin_amount))
    return float(d.biz_amount or d.fin_amount or 0)
