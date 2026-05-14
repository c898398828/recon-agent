from decimal import Decimal
from recon_agent.shared.decimal_utils import (
    to_decimal, amounts_within_tolerance, TOLERANCE
)


def test_to_decimal_from_float():
    assert to_decimal(1.005) == Decimal("1.01")


def test_within_tolerance_at_boundary():
    assert amounts_within_tolerance(Decimal("100.00"), Decimal("100.02"))
    assert not amounts_within_tolerance(Decimal("100.00"), Decimal("100.03"))


def test_tolerance_value():
    assert TOLERANCE == Decimal("0.02")
