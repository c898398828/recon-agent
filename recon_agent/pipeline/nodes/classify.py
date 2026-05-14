import asyncio
from decimal import Decimal

import polars as pl

from recon_agent.pipeline.state import ReconState
from recon_agent.shared.config import settings
from recon_agent.shared.llm import get_llm
from recon_agent.shared.models import (
    ClassifiedDiff,
    Diff,
    DiffType,
)

TOLERANCE = Decimal(str(settings.tolerance))
TAX_RATE = Decimal(str(settings.tax_rate))

AMOUNT_DIFF_PROMPT = """你是对账归因助手。当前差异:
- biz_amount: {biz_amount}
- fin_amount: {fin_amount}
- biz_event_time: {biz_event_time}
- fin_post_date: {fin_post_date}

请用一句话解释可能原因,并给出置信度。**必须只引用上面列出的字段值,不得编造**。
返回 JSON 格式:
{{
  "explanation": "...",
  "confidence": 0.0~1.0,
  "cited_values": {{"biz_amount": "...", "fin_amount": "..."}}
}}
"""

AMOUNT_DIFF_SCHEMA = {
    "type": "object",
    "required": ["explanation", "confidence", "cited_values"],
    "properties": {
        "explanation": {"type": "string"},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "cited_values": {"type": "object"},
    },
}


def _rule_classify(
    recon_id: str,
    diff: Diff,
    known: set[str],
) -> ClassifiedDiff | None:
    """Run all six pure-rule branches. Returns None if AMOUNT (LLM) fallback needed.

    Order is from most-specific structural signal to most-generic:
    MISSING -> GRANULARITY -> CALIBER -> SUBJECT -> TIMING -> (None -> AMOUNT/LLM).
    """

    # Rule 5: MISSING — one side empty
    if diff.fin_amount is None or diff.biz_amount is None:
        return ClassifiedDiff(
            recon_id=recon_id, diff=diff, type=DiffType.MISSING,
            confidence=1.0, source="rule",
        )

    timing_days = None
    if diff.biz_event_time and diff.fin_post_date:
        timing_days = (diff.fin_post_date - diff.biz_event_time.date()).days

    # Rule 3: GRANULARITY — 1:N split (specific structural signal; check before TIMING)
    if (
        diff.fin_count
        and diff.fin_count > 1
        and diff.fin_sum is not None
        and abs(diff.biz_amount - diff.fin_sum) < TOLERANCE
    ):
        return ClassifiedDiff(
            recon_id=recon_id, diff=diff, type=DiffType.GRANULARITY,
            confidence=0.95, source="rule",
        )

    # Rule 2: CALIBER — tax inclusive vs exclusive
    if abs(diff.biz_amount - diff.fin_amount * (1 + TAX_RATE)) < TOLERANCE:
        return ClassifiedDiff(
            recon_id=recon_id, diff=diff, type=DiffType.CALIBER,
            confidence=0.95, source="rule",
        )

    # Rule 4: SUBJECT — subject_code not in mapping (check before TIMING so a
    # subject mismatch isn't masked by date-equality on an otherwise matching pair).
    # Skip when no map rules are configured (otherwise everything would be SUBJECT).
    if known and diff.subject_code and diff.subject_code not in known:
        return ClassifiedDiff(
            recon_id=recon_id, diff=diff, type=DiffType.SUBJECT,
            confidence=1.0, source="rule",
        )

    # Rule 1: TIMING — equal amount + T+N tolerance (days must actually differ)
    if (
        diff.amount_equal
        and timing_days is not None
        and 1 <= timing_days <= settings.timing_tolerance_days
    ):
        return ClassifiedDiff(
            recon_id=recon_id, diff=diff, type=DiffType.TIMING,
            confidence=1.0, source="rule",
        )

    return None


def classify_one(
    recon_id: str,
    diff: Diff,
    known_subject_codes: set[str] | None = None,
) -> ClassifiedDiff:
    """Synchronous entry point. Runs rules; uses asyncio.run for LLM fallback."""
    known = known_subject_codes or set()
    ruled = _rule_classify(recon_id, diff, known)
    if ruled is not None:
        return ruled
    return _classify_with_llm_sync(recon_id, diff)


def _classify_with_llm_sync(recon_id: str, diff: Diff) -> ClassifiedDiff:
    prompt = AMOUNT_DIFF_PROMPT.format(
        biz_amount=diff.biz_amount,
        fin_amount=diff.fin_amount,
        biz_event_time=diff.biz_event_time,
        fin_post_date=diff.fin_post_date,
    )
    llm = get_llm()
    try:
        result = asyncio.run(
            llm.complete_json(
                [{"role": "user", "content": prompt}], AMOUNT_DIFF_SCHEMA
            )
        )
        return ClassifiedDiff(
            recon_id=recon_id, diff=diff, type=DiffType.AMOUNT,
            confidence=float(result.get("confidence", 0.0)),
            source="llm",
            llm_citation=result.get("cited_values", {}),
            note=result.get("explanation", ""),
        )
    except Exception as e:
        return ClassifiedDiff(
            recon_id=recon_id, diff=diff, type=DiffType.AMOUNT,
            confidence=0.0, source="llm", note=f"llm failed: {e}",
        )


async def classify_one_async(
    recon_id: str,
    diff: Diff,
    known_subject_codes: set[str] | None = None,
) -> ClassifiedDiff:
    known = known_subject_codes or set()
    ruled = _rule_classify(recon_id, diff, known)
    if ruled is not None:
        return ruled

    prompt = AMOUNT_DIFF_PROMPT.format(
        biz_amount=diff.biz_amount,
        fin_amount=diff.fin_amount,
        biz_event_time=diff.biz_event_time,
        fin_post_date=diff.fin_post_date,
    )
    try:
        result = await get_llm().complete_json(
            [{"role": "user", "content": prompt}], AMOUNT_DIFF_SCHEMA,
        )
        return ClassifiedDiff(
            recon_id=recon_id, diff=diff, type=DiffType.AMOUNT,
            confidence=float(result.get("confidence", 0.0)),
            source="llm",
            llm_citation=result.get("cited_values", {}),
            note=result.get("explanation", ""),
        )
    except Exception as e:
        return ClassifiedDiff(
            recon_id=recon_id, diff=diff, type=DiffType.AMOUNT,
            confidence=0.0, source="llm", note=f"llm failed: {e}",
        )


def _to_decimal(v):
    return Decimal(str(v)) if v is not None else None


def _build_diff_from_joined_row(row: dict) -> Diff:
    """Build a Diff from a row of biz_groups⋈fin_groups outer-join."""
    biz_amount = row.get("biz_amount")
    fin_amount = row.get("fin_amount")
    biz_key = row.get("biz_key") or row.get("biz_key_fin")
    fin_count = row.get("fin_count") or 0
    entry_ids = row.get("entry_ids") or []
    subject_code = row.get("subject_code")
    if subject_code is not None:
        subject_code = str(subject_code)
    return Diff(
        biz_key=biz_key,
        entry_ids=list(entry_ids),
        biz_amount=_to_decimal(biz_amount),
        fin_amount=_to_decimal(fin_amount),
        biz_event_time=row.get("biz_event_time"),
        fin_post_date=row.get("fin_post_date"),
        subject_code=subject_code,
        fin_count=int(fin_count or 0),
        fin_sum=_to_decimal(fin_amount) if fin_count and fin_count > 1 else None,
    )


async def classify(state: ReconState) -> ReconState:
    """
    Walk the full outer join of biz_groups⋈fin_groups and classify every pair.

    A pair becomes a Diff iff any rule (TIMING/CALIBER/GRANULARITY/SUBJECT/MISSING/AMOUNT)
    fires; otherwise it stays a clean match. Pairs that classify into a diff are removed
    from `state.matches` so persist writes each biz_key exactly once.
    """
    known = await _load_known_subject_codes()
    classified: list[ClassifiedDiff] = []
    diff_keys: set[str] = set()

    if state.biz_groups is not None and state.fin_groups is not None:
        joined = state.biz_groups.join(
            state.fin_groups, on="biz_key", how="full", suffix="_fin"
        )
        for row in joined.to_dicts():
            d = _build_diff_from_joined_row(row)
            if d.biz_key is None:
                continue
            ruled = _rule_classify("__probe__", d, known)
            if ruled is None and d.biz_amount is not None and d.fin_amount is not None:
                # Both sides present and pass all rule checks: only emit a diff
                # if the amounts differ beyond tolerance (AMOUNT/LLM case).
                if abs(d.biz_amount - d.fin_amount) <= TOLERANCE:
                    continue
            rid = f"r-{state.batch_id}-{d.biz_key}"
            classified.append(await classify_one_async(rid, d, known))
            diff_keys.add(d.biz_key)

    # Filter matches so a biz_key never appears as both matched + diff.
    filtered_matches = tuple(
        m for m in state.matches if not any(k in diff_keys for k in m.biz_keys)
    )

    return state.replace(matches=filtered_matches, classified=tuple(classified))


async def _load_known_subject_codes() -> set[str]:
    from sqlalchemy import select
    from recon_agent.shared.db import SessionLocal
    from recon_agent.shared.orm import MapRule
    async with SessionLocal() as s:
        rows = (
            await s.execute(
                select(MapRule.subject_code).where(MapRule.active.is_(True))
            )
        ).scalars().all()
        return set(rows)
