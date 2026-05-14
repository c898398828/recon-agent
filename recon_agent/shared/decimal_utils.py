from decimal import Decimal, ROUND_HALF_UP

TOLERANCE = Decimal("0.02")
TWO_PLACES = Decimal("0.01")


def to_decimal(v) -> Decimal:
    if isinstance(v, Decimal):
        return v.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    return Decimal(str(v)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def amounts_within_tolerance(a: Decimal, b: Decimal, tol: Decimal = TOLERANCE) -> bool:
    return abs(to_decimal(a) - to_decimal(b)) <= tol
