from dataclasses import dataclass
from dataclasses import replace as _replace
from typing import Any
import polars as pl
from recon_agent.shared.models import (
    Match, ClassifiedDiff, TriggerInfo, ErrorInfo,
)


@dataclass(frozen=True)
class ReconState:
    batch_id: str
    trigger: TriggerInfo
    biz_events: pl.DataFrame | None = None
    fin_entries: pl.DataFrame | None = None
    biz_groups: pl.DataFrame | None = None
    fin_groups: pl.DataFrame | None = None
    matches: tuple[Match, ...] = ()
    unmatched_biz: pl.DataFrame | None = None
    unmatched_fin: pl.DataFrame | None = None
    classified: tuple[ClassifiedDiff, ...] = ()
    error: ErrorInfo | None = None

    def replace(self, **changes: Any) -> "ReconState":
        return _replace(self, **changes)
