from decimal import Decimal

import polars as pl

from recon_agent.pipeline.state import ReconState
from recon_agent.shared.config import settings
from recon_agent.shared.models import Match

TOLERANCE = Decimal(str(settings.tolerance))


async def match(state: ReconState) -> ReconState:
    if state.biz_groups is None or state.fin_groups is None:
        return state

    joined = state.biz_groups.join(
        state.fin_groups, on="biz_key", how="full", suffix="_fin"
    )

    both_present = joined.filter(
        pl.col("biz_amount").is_not_null() & pl.col("fin_amount").is_not_null()
    )

    matched_rows = both_present.with_columns(
        diff=(pl.col("biz_amount") - pl.col("fin_amount")).abs(),
    ).filter(pl.col("diff") <= TOLERANCE)

    matches: list[Match] = []
    for row in matched_rows.to_dicts():
        biz_key = row.get("biz_key") or row.get("biz_key_fin")
        matches.append(
            Match(
                biz_keys=[biz_key],
                entry_ids=list(row.get("entry_ids") or []),
                match_path={
                    "rule": "amount_equal_one_to_one",
                    "tolerance": str(TOLERANCE),
                    "biz_amount": str(row["biz_amount"]),
                    "fin_amount": str(row["fin_amount"]),
                },
                biz_amount=Decimal(str(row["biz_amount"])),
                fin_amount=Decimal(str(row["fin_amount"])),
            )
        )

    matched_keys = {m.biz_keys[0] for m in matches}
    unmatched_biz = state.biz_groups.filter(
        ~pl.col("biz_key").is_in(list(matched_keys))
    )
    unmatched_fin = state.fin_groups.filter(
        ~pl.col("biz_key").is_in(list(matched_keys))
    )

    return state.replace(
        matches=tuple(matches),
        unmatched_biz=unmatched_biz,
        unmatched_fin=unmatched_fin,
    )
