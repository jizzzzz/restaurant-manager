"""Money as integer paise (1 rupee = 100 paise): no floating-point drift in totals.

Display uses the Indian digit grouping (lakh / crore): 12,34,567.50.
"""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

RUPEE = "₹"


def to_paise(value):
    """Parses rupees ("1,234.5", "₹ 99", 12.5, Decimal) into paise. Raises ValueError."""
    if isinstance(value, int):
        return value * 100
    text = str(value).strip().replace(RUPEE, "").replace(",", "").replace(" ", "")
    if not text:
        raise ValueError("empty amount")
    try:
        d = Decimal(text)
    except InvalidOperation:
        raise ValueError("not an amount: %r" % value) from None
    if not d.is_finite():
        raise ValueError("not an amount: %r" % value)
    return int((d * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def div_round(num, den):
    """num / den rounded half away from zero, on integers."""
    if den == 0:
        raise ZeroDivisionError
    q, r = divmod(abs(num), abs(den))
    if 2 * r >= abs(den):
        q += 1
    return q if (num >= 0) == (den > 0) else -q


def group_indian(n):
    """Groups a non-negative integer the Indian way: 1234567 -> '12,34,567'."""
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts) + "," + tail


def fmt(paise, symbol=True, decimals=True):
    """1234567 paise -> '₹12,345.67'; negative -> '-₹12.00'."""
    sign = "-" if paise < 0 else ""
    rupees, p = divmod(abs(paise), 100)
    text = group_indian(rupees) + (".%02d" % p if decimals else "")
    return sign + (RUPEE if symbol else "") + text


def plain(paise):
    """For editing fields and exports: '12345.67' (no grouping, no symbol)."""
    sign = "-" if paise < 0 else ""
    rupees, p = divmod(abs(paise), 100)
    return "%s%d.%02d" % (sign, rupees, p)


def pct(bp):
    """Basis points to a label: 500 -> '5%', 250 -> '2.5%'."""
    whole, frac = divmod(bp, 100)
    return ("%d" % whole if not frac else ("%d.%02d" % (whole, frac)).rstrip("0")) + "%"
