"""Discount rules for order totals."""

BULK_THRESHOLD = 10  # orders of this many items or more get the bulk rate
BULK_RATE = 0.10


def apply_discount(total: float, rate: float) -> float:
    """Return total reduced by rate (0.15 means 15% off), rounded to cents."""
    if not 0 <= rate < 1:
        raise ValueError(f"rate must be in [0, 1), got {rate}")
    return round(total * (1 - rate), 2)


def _is_bulk(quantity: int) -> bool:
    return quantity >= BULK_THRESHOLD


def bulk_price(unit_price: float, quantity: int) -> float:
    """Price for `quantity` units; bulk orders get BULK_RATE off."""
    total = unit_price * quantity
    return apply_discount(total, BULK_RATE) if _is_bulk(quantity) else round(total, 2)


def order_summary(unit_price: float, quantity: int) -> str:
    price = bulk_price(unit_price, quantity)
    label = " (bulk)" if _is_bulk(quantity) else ""
    return f"{quantity} x {unit_price:.2f} = {price:.2f}{label}"
