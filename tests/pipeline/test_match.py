from decimal import Decimal

import polars as pl
import pytest

from recon_agent.pipeline.nodes.match import match
from recon_agent.pipeline.state import ReconState
from recon_agent.shared.models import TriggerInfo


def _state_with_groups(biz, fin):
    return ReconState(
        batch_id="b1",
        trigger=TriggerInfo(type="api", user="t", reason=""),
        biz_groups=biz,
        fin_groups=fin,
    )


@pytest.mark.asyncio
async def test_match_one_to_one_exact():
    biz = pl.DataFrame(
        {
            "biz_key": ["ORD-1"],
            "biz_amount": [Decimal("100.00")],
            "biz_tax": [Decimal("0")],
            "biz_event_time": ["2026-05-14T10:00:00Z"],
            "event_ids": [["e1"]],
        },
        schema_overrides={
            "biz_amount": pl.Decimal(precision=18, scale=2),
            "biz_tax": pl.Decimal(precision=18, scale=2),
        },
    )
    fin = pl.DataFrame(
        {
            "biz_key": ["ORD-1"],
            "fin_amount": [Decimal("100.00")],
            "fin_post_date": ["2026-05-14"],
            "subject_code": ["6001"],
            "entry_ids": [["f1"]],
            "fin_count": [1],
        },
        schema_overrides={"fin_amount": pl.Decimal(precision=18, scale=2)},
    )
    s = await match(_state_with_groups(biz, fin))
    assert len(s.matches) == 1
    assert s.matches[0].biz_keys == ["ORD-1"]
    assert s.unmatched_biz.height == 0


@pytest.mark.asyncio
async def test_match_within_tolerance():
    biz = pl.DataFrame(
        {
            "biz_key": ["ORD-1"],
            "biz_amount": [Decimal("100.00")],
            "biz_tax": [Decimal("0")],
            "biz_event_time": ["2026-05-14T10:00:00Z"],
            "event_ids": [["e1"]],
        },
        schema_overrides={
            "biz_amount": pl.Decimal(precision=18, scale=2),
            "biz_tax": pl.Decimal(precision=18, scale=2),
        },
    )
    fin = pl.DataFrame(
        {
            "biz_key": ["ORD-1"],
            "fin_amount": [Decimal("100.02")],
            "fin_post_date": ["2026-05-14"],
            "subject_code": ["6001"],
            "entry_ids": [["f1"]],
            "fin_count": [1],
        },
        schema_overrides={"fin_amount": pl.Decimal(precision=18, scale=2)},
    )
    s = await match(_state_with_groups(biz, fin))
    assert len(s.matches) == 1  # 容差 0.02 内


@pytest.mark.asyncio
async def test_unmatched_biz_only():
    biz = pl.DataFrame(
        {
            "biz_key": ["ORD-1"],
            "biz_amount": [Decimal("100.00")],
            "biz_tax": [Decimal("0")],
            "biz_event_time": ["2026-05-14T10:00:00Z"],
            "event_ids": [["e1"]],
        },
        schema_overrides={
            "biz_amount": pl.Decimal(precision=18, scale=2),
            "biz_tax": pl.Decimal(precision=18, scale=2),
        },
    )
    fin = pl.DataFrame(
        schema={
            "biz_key": pl.Utf8,
            "fin_amount": pl.Decimal(precision=18, scale=2),
            "fin_post_date": pl.Utf8,
            "subject_code": pl.Utf8,
            "entry_ids": pl.List(pl.Utf8),
            "fin_count": pl.Int64,
        },
    )
    s = await match(_state_with_groups(biz, fin))
    assert len(s.matches) == 0
    assert s.unmatched_biz.height == 1
