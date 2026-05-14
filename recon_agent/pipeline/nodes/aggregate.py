import polars as pl
from recon_agent.pipeline.state import ReconState


async def aggregate(state: ReconState) -> ReconState:
    if state.biz_events is None or state.fin_entries is None:
        return state

    biz_groups = (
        state.biz_events.lazy()
        .group_by("biz_key")
        .agg(
            pl.col("amount").sum().alias("biz_amount"),
            pl.col("tax_amount").sum().alias("biz_tax"),
            pl.col("event_time").min().alias("biz_event_time"),
            pl.col("event_id").alias("event_ids"),
        )
        .collect()
    )

    fin_groups = (
        state.fin_entries.lazy()
        .group_by("biz_key")
        .agg(
            (pl.col("debit") - pl.col("credit")).sum().alias("fin_amount"),
            pl.col("post_date").min().alias("fin_post_date"),
            pl.col("subject_code").first().alias("subject_code"),
            pl.col("entry_id").alias("entry_ids"),
            pl.col("entry_id").len().alias("fin_count"),
        )
        .collect()
    )

    return state.replace(biz_groups=biz_groups, fin_groups=fin_groups)
