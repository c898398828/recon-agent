from datetime import datetime, date
from decimal import Decimal
from recon_agent.shared.models import Match, Diff, ClassifiedDiff, DiffType


def test_match_immutable():
    m = Match(biz_keys=["b1"], entry_ids=["e1"], match_path={"rule": "amount_equal"})
    import dataclasses
    assert dataclasses.is_dataclass(m)
    try:
        m.biz_keys = []
        assert False, "should be frozen"
    except dataclasses.FrozenInstanceError:
        pass


def test_classified_diff_with_llm_citation():
    c = ClassifiedDiff(
        recon_id="r-1", diff=Diff(biz_key="b1", biz_amount=Decimal("100"), fin_amount=Decimal("99")),
        type=DiffType.AMOUNT, confidence=0.6, source="llm",
        llm_citation={"biz_amount": "100", "fin_amount": "99"},
    )
    assert c.need_review is True  # confidence < 0.8
