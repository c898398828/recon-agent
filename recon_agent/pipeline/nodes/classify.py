import asyncio
from decimal import Decimal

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
    """Run all six pure-rule branches. Returns None if AMOUNT (LLM) fallback needed."""

    # Rule 5: MISSING — one side empty
    if diff.fin_amount is None or diff.biz_amount is None:
        return ClassifiedDiff(
            recon_id=recon_id, diff=diff, type=DiffType.MISSING,
            confidence=1.0, source="rule",
        )

    timing_days = None
    if diff.biz_event_time and diff.fin_post_date:
        timing_days = (diff.fin_post_date - diff.biz_event_time.date()).days

    # Rule 1: TIMING — equal amount + T+N tolerance
    if (
        diff.amount_equal
        and timing_days is not None
        and 0 <= timing_days <= settings.timing_tolerance_days
    ):
        return ClassifiedDiff(
            recon_id=recon_id, diff=diff, type=DiffType.TIMING,
            confidence=1.0, source="rule",
        )

    # Rule 2: CALIBER — tax inclusive vs exclusive
    if abs(diff.biz_amount - diff.fin_amount * (1 + TAX_RATE)) < TOLERANCE:
        return ClassifiedDiff(
            recon_id=recon_id, diff=diff, type=DiffType.CALIBER,
            confidence=0.95, source="rule",
        )

    # Rule 3: GRANULARITY — 1:N split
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

    # Rule 4: SUBJECT — subject_code not in mapping
    if diff.subject_code and diff.subject_code not in known:
        return ClassifiedDiff(
            recon_id=recon_id, diff=diff, type=DiffType.SUBJECT,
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


async def classify(state: ReconState) -> ReconState:
    """对所有 unmatched 跑归因。"""
    known = await _load_known_subject_codes()
    classified: list[ClassifiedDiff] = []

    if state.unmatched_biz is not None:
        for row in state.unmatched_biz.to_dicts():
            biz_amount = row.get("biz_amount")
            d = Diff(
                biz_key=row["biz_key"],
                biz_amount=Decimal(str(biz_amount)) if biz_amount is not None else None,
                biz_event_time=row.get("biz_event_time"),
            )
            rid = f"r-{state.batch_id}-biz-{row['biz_key']}"
            classified.append(await classify_one_async(rid, d, known))

    if state.unmatched_fin is not None:
        for row in state.unmatched_fin.to_dicts():
            fin_amount = row.get("fin_amount")
            d = Diff(
                biz_key=row["biz_key"],
                fin_amount=Decimal(str(fin_amount)) if fin_amount is not None else None,
                fin_post_date=row.get("fin_post_date"),
                subject_code=row.get("subject_code"),
                fin_count=row.get("fin_count", 1) or 1,
            )
            rid = f"r-{state.batch_id}-fin-{row['biz_key']}"
            classified.append(await classify_one_async(rid, d, known))

    return state.replace(classified=tuple(classified))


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
