import polars as pl
from recon_agent.pipeline.state import ReconState
from recon_agent.shared.models import ErrorInfo

BIZ_REQUIRED = {"event_id", "biz_key", "event_type", "amount", "tax_amount", "event_time", "currency"}
FIN_REQUIRED = {"entry_id", "biz_key", "subject_code", "debit", "credit", "post_date"}


async def load(state: ReconState) -> ReconState:
    try:
        biz = pl.read_csv(
            state.trigger.csv_biz_path,
            schema_overrides={
                "amount": pl.Decimal(precision=18, scale=2),
                "tax_amount": pl.Decimal(precision=18, scale=2),
            },
            try_parse_dates=True,
        )
        if not BIZ_REQUIRED.issubset(set(biz.columns)):
            missing = BIZ_REQUIRED - set(biz.columns)
            return state.replace(error=ErrorInfo(
                node="load", message=f"biz schema mismatch, missing: {missing}",
                payload={"got": biz.columns, "expected": list(BIZ_REQUIRED)},
            ))
        fin = pl.read_csv(
            state.trigger.csv_fin_path,
            schema_overrides={
                "debit": pl.Decimal(precision=18, scale=2),
                "credit": pl.Decimal(precision=18, scale=2),
            },
            try_parse_dates=True,
        )
        if not FIN_REQUIRED.issubset(set(fin.columns)):
            missing = FIN_REQUIRED - set(fin.columns)
            return state.replace(error=ErrorInfo(
                node="load", message=f"fin schema mismatch, missing: {missing}",
                payload={"got": fin.columns, "expected": list(FIN_REQUIRED)},
            ))
        return state.replace(biz_events=biz, fin_entries=fin)
    except Exception as e:
        return state.replace(error=ErrorInfo(
            node="load", message=f"load failed: {e}", payload={},
        ))
