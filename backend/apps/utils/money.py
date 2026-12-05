"""Money parsing shared by every service that accepts an amount (API, CSV, agent)."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from apps.utils import error_codes
from apps.utils.exceptions import AppError

CENT = Decimal("0.01")
# DecimalField(max_digits=18, decimal_places=2) ceiling.
MAX_AMOUNT = Decimal("9999999999999999.99")


def to_money(value) -> Decimal:
    """Parse any numeric input into a 2dp Decimal; reject NaN/inf/out-of-range values."""
    try:
        amount = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise AppError("Amount is not a valid number.", code=error_codes.INVALID_AMOUNT) from exc
    if not amount.is_finite():
        raise AppError("Amount is not a valid number.", code=error_codes.INVALID_AMOUNT)
    # Range check BEFORE quantize: quantizing 1e999 to cents overflows the context precision.
    if abs(amount) > MAX_AMOUNT:
        raise AppError("Amount is too large.", code=error_codes.INVALID_AMOUNT)
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def positive_money(value, *, label: str = "Amount") -> Decimal:
    amount = to_money(value)
    if amount <= 0:
        raise AppError(f"{label} must be positive.", code=error_codes.INVALID_AMOUNT)
    return amount


def q2(value) -> Decimal:
    """Normalise DB aggregates (SQLite returns Decimal('3700'), Postgres Decimal('3700.00'))."""
    return (value if value is not None else Decimal("0")).quantize(CENT, rounding=ROUND_HALF_UP)
