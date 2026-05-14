from datetime import date, datetime
from decimal import Decimal

from recon_agent.pipeline.nodes.classify import classify_one
from recon_agent.shared.llm import FakeLLMClient, reset_llm_for_test
from recon_agent.shared.models import Diff, DiffType


def _diff(**kw):
    return Diff(**{**dict(biz_key="b1"), **kw})


def test_classify_timing():
    d = _diff(
        biz_amount=Decimal("100"),
        fin_amount=Decimal("100"),
        biz_event_time=datetime(2026, 5, 14),
        fin_post_date=date(2026, 5, 16),
    )
    c = classify_one("r-1", d)
    assert c.type == DiffType.TIMING
    assert c.source == "rule"


def test_classify_caliber_tax_inclusive():
    d = _diff(biz_amount=Decimal("113"), fin_amount=Decimal("100"))
    c = classify_one("r-1", d)
    assert c.type == DiffType.CALIBER


def test_classify_granularity():
    d = _diff(
        biz_amount=Decimal("100"),
        fin_amount=Decimal("30"),
        fin_count=4,
        fin_sum=Decimal("100"),
    )
    c = classify_one("r-1", d)
    assert c.type == DiffType.GRANULARITY


def test_classify_subject_unknown_code():
    d = _diff(
        biz_amount=Decimal("100"),
        fin_amount=Decimal("80"),
        subject_code="9999",
    )  # 不在映射表
    c = classify_one("r-1", d, known_subject_codes={"6001"})
    assert c.type == DiffType.SUBJECT


def test_classify_missing_one_side():
    d = _diff(biz_amount=Decimal("100"), fin_amount=None)
    c = classify_one("r-1", d)
    assert c.type == DiffType.MISSING


def test_classify_amount_fallback_uses_llm():
    fake = FakeLLMClient(
        responses=[
            {
                "explanation": "金额相差 7 元,无明确原因",
                "confidence": 0.6,
                "cited_values": {"biz_amount": "100", "fin_amount": "93"},
            }
        ]
    )
    reset_llm_for_test(fake)

    d = _diff(
        biz_amount=Decimal("100"),
        fin_amount=Decimal("93"),
        subject_code="6001",
    )
    c = classify_one("r-1", d, known_subject_codes={"6001"})
    assert c.type == DiffType.AMOUNT
    assert c.source == "llm"
    assert c.confidence == 0.6
    assert c.need_review is True
