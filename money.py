"""Money helpers. All amounts are stored as whole cents (integers) so sums never drift.

The API speaks dollars (e.g. 19.99); we convert at the edges with these helpers.
"""
from decimal import ROUND_HALF_UP, Decimal


def to_cents(value):
    """19.99 -> 1999. None stays None. Rounds half up."""
    if value is None:
        return None
    return int((Decimal(str(value)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def to_dollars(cents):
    """1999 -> 19.99. None stays None."""
    if cents is None:
        return None
    return cents / 100


def percent_of(cents, pct):
    """pct percent of an amount in cents, rounded half up to a whole cent."""
    return int((Decimal(cents) * Decimal(str(pct)) / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
