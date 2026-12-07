"""GST on restaurant bills (India).

- Restaurant service (SAC 996331) is usually 5% without input tax credit; restaurants in hotels
  with a room tariff of Rs 7,500 or more charge 18% with credit. The rate is set per menu item.
- Intra-state supply: the tax is split equally into CGST and SGST.
- Prices may be entered inclusive or exclusive of GST (a setting).
- A bill-level discount is shared across lines in proportion to their value, before tax.
- The payable total is rounded to the nearest rupee; the difference is shown as "Round off".
- Orders through an e-commerce operator (Swiggy, Zomato...) carry no GST on the restaurant's
  bill: the operator pays it under section 9(5) of the CGST Act.

All amounts are integer paise; rates are basis points (500 = 5%).
"""
from dataclasses import dataclass, field

from .money import div_round

RESTAURANT_SAC = "996331"
COMMON_RATES = (0, 500, 1200, 1800)


@dataclass
class Line:
    qty: int                 # units (integer; half plates are separate menu items)
    price: int               # paise per unit, as entered (incl. or excl. GST per bill setting)
    rate: int                # GST basis points


@dataclass
class LineTax:
    gross: int               # qty x price
    discount: int
    taxable: int
    cgst: int
    sgst: int

    @property
    def tax(self):
        return self.cgst + self.sgst

    @property
    def total(self):
        return self.taxable + self.tax


@dataclass
class Bill:
    lines: list = field(default_factory=list)   # LineTax per input line
    subtotal: int = 0        # sum of gross (as entered)
    discount: int = 0
    taxable: int = 0
    cgst: int = 0
    sgst: int = 0
    round_off: int = 0
    total: int = 0           # payable, whole rupees
    by_rate: dict = field(default_factory=dict)  # rate -> [taxable, cgst, sgst]

    @property
    def tax(self):
        return self.cgst + self.sgst


def discount_amount(subtotal, kind, value):
    """kind 'pct' (value in basis points) or 'amt' (value in paise); never more than subtotal."""
    if not value or subtotal <= 0:
        return 0
    if kind == "pct":
        d = div_round(subtotal * value, 10000)
    elif kind == "amt":
        d = value
    else:
        raise ValueError("discount kind must be 'pct' or 'amt'")
    return max(0, min(subtotal, d))


def _share(total, weights):
    """Splits `total` across `weights` proportionally; the parts add up exactly."""
    s = sum(weights)
    if s <= 0 or total == 0:
        return [0] * len(weights)
    parts = [total * w // s for w in weights]
    # hand out the remainder to the largest fractional parts (stable, deterministic)
    rem = total - sum(parts)
    order = sorted(range(len(weights)), key=lambda i: (-(total * weights[i] % s), i))
    for i in order[:rem]:
        parts[i] += 1
    return parts


def compute(lines, inclusive=True, discount_kind=None, discount_value=0, tax_free=False,
            round_to_rupee=True):
    """Computes a bill. tax_free=True for aggregator (section 9(5)) orders."""
    grosses = [ln.qty * ln.price for ln in lines]
    subtotal = sum(grosses)
    disc = discount_amount(subtotal, discount_kind, discount_value) if discount_kind else 0
    shares = _share(disc, grosses)
    bill = Bill(subtotal=subtotal, discount=disc)
    for ln, gross, d in zip(lines, grosses, shares):
        value = gross - d                            # after discount, as entered
        rate = 0 if tax_free else ln.rate
        if inclusive and rate:
            taxable = div_round(value * 10000, 10000 + rate)
            tax = value - taxable
        else:
            taxable = value
            tax = div_round(value * rate, 10000)
        cgst = div_round(tax, 2)
        sgst = tax - cgst
        lt = LineTax(gross=gross, discount=d, taxable=taxable, cgst=cgst, sgst=sgst)
        bill.lines.append(lt)
        bill.taxable += taxable
        bill.cgst += cgst
        bill.sgst += sgst
        slot = bill.by_rate.setdefault(rate, [0, 0, 0])
        slot[0] += taxable
        slot[1] += cgst
        slot[2] += sgst
    exact = bill.taxable + bill.cgst + bill.sgst
    bill.total = div_round(exact, 100) * 100 if round_to_rupee else exact
    bill.round_off = bill.total - exact
    return bill


def fy_label(d):
    """Indian financial year (April-March) for a date: 2026-12-07 -> '2026-27'."""
    start = d.year if d.month >= 4 else d.year - 1
    return "%d-%02d" % (start, (start + 1) % 100)


GSTIN_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin_valid(gstin):
    """Checks a 15-character GSTIN, including its check digit."""
    g = (gstin or "").strip().upper()
    if len(g) != 15 or any(c not in GSTIN_CHARS for c in g):
        return False
    total = 0
    for i, c in enumerate(g[:14]):
        v = GSTIN_CHARS.index(c) * (2 if i % 2 else 1)
        total += v // 36 + v % 36
    return GSTIN_CHARS[(36 - total % 36) % 36] == g[14]
