from datetime import datetime
from decimal import Decimal

import polars as pl
import pytest

from recon_agent.pipeline.nodes.aggregate import aggregate
from recon_agent.pipeline.state import ReconState
from recon_agent.shared.models import TriggerInfo


@pytest.mark.asyncio
async def test_aggregate_sums_by_biz_key():
    biz = pl.DataFrame(
        {
            "event_id": ["e1", "e2"],
            "biz_key": ["ORD-1", "ORD-1"],
            "event_type": ["confirm", "confirm"],
            "amount": [Decimal("100.00"), Decimal("50.00")],
            "tax_amount": [Decimal("13.00"), Decimal("7.00")],
            "event_time": [
                datetime(2026, 5, 14, 10, 0, 0),
                datetime(2026, 5, 14, 11, 0, 0),
            ],
            "currency": ["CNY", "CNY"],
        },
        schema_overrides={
            "amount": pl.Decimal(precision=18, scale=2),
            "tax_amount": pl.Decimal(precision=18, scale=2),
        },
    )
    fin = pl.DataFrame(
        {
            "entry_id": ["f1"],
            "biz_key": ["ORD-1"],
            "subject_code": ["6001"],
            "debit": [Decimal("150.00")],
            "credit": [Decimal("0")],
            "post_date": ["2026-05-14"],
        },
        schema_overrides={
            "debit": pl.Decimal(precision=18, scale=2),
            "credit": pl.Decimal(precision=18, scale=2),
        },
    )
    s = ReconState(
        batch_id="b1",
        trigger=TriggerInfo(type="api", user="t", reason=""),
        biz_events=biz,
        fin_entries=fin,
    )
    s2 = await aggregate(s)
    g = s2.biz_groups.filter(pl.col("biz_key") == "ORD-1")
    assert g.height == 1
    assert float(g["biz_amount"][0]) == 150.0

    fg = s2.fin_groups.filter(pl.col("biz_key") == "ORD-1")
    assert fg.height == 1
    assert float(fg["fin_amount"][0]) == 150.0
    assert fg["fin_count"][0] == 1
