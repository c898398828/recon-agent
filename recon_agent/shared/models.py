from dataclasses import dataclass, field
from datetime import datetime, date
from decimal import Decimal
from enum import Enum


class DiffType(str, Enum):
    TIMING = "TIMING"
    CALIBER = "CALIBER"
    GRANULARITY = "GRANULARITY"
    SUBJECT = "SUBJECT"
    MISSING = "MISSING"
    AMOUNT = "AMOUNT"


@dataclass(frozen=True)
class Match:
    biz_keys: list[str]
    entry_ids: list[str]
    match_path: dict   # {rule, tolerance, ...}
    biz_amount: Decimal | None = None
    fin_amount: Decimal | None = None
    timing_diff_days: int | None = None


@dataclass(frozen=True)
class Diff:
    biz_key: str | None = None
    entry_ids: list[str] = field(default_factory=list)
    biz_amount: Decimal | None = None
    fin_amount: Decimal | None = None
    biz_event_time: datetime | None = None
    fin_post_date: date | None = None
    subject_code: str | None = None
    fin_count: int = 0
    fin_sum: Decimal | None = None

    @property
    def amount_equal(self) -> bool:
        if self.biz_amount is None or self.fin_amount is None:
            return False
        return abs(self.biz_amount - self.fin_amount) <= Decimal("0.02")


@dataclass(frozen=True)
class ClassifiedDiff:
    recon_id: str
    diff: Diff
    type: DiffType
    confidence: float
    source: str  # "rule" | "llm"
    llm_citation: dict | None = None
    note: str = ""

    @property
    def need_review(self) -> bool:
        return self.confidence < 0.8


@dataclass(frozen=True)
class TriggerInfo:
    type: str         # cron / api / replay / agent_rerun
    user: str | None
    reason: str | None
    csv_biz_path: str | None = None
    csv_fin_path: str | None = None


@dataclass(frozen=True)
class ErrorInfo:
    node: str
    message: str
    payload: dict
