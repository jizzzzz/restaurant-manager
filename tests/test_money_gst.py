import datetime as dt

import pytest

from restomgr import gst, money
from restomgr.receipts import half_rate


@pytest.mark.parametrize("text,paise", [
    ("1,234.5", 123450), ("₹ 99", 9900), (12, 1200), ("0.005", 1), ("-3.10", -310), ("12.344", 1234),
])
def test_to_paise(text, paise):
    assert money.to_paise(text) == paise


@pytest.mark.parametrize("bad", ["", "abc", "NaN", "inf", "1.2.3"])
def test_to_paise_rejects(bad):
    with pytest.raises(ValueError):
        money.to_paise(bad)


def test_indian_grouping_and_format():
    assert money.group_indian(1234567) == "12,34,567"
    assert money.group_indian(100000000) == "10,00,00,000"
    assert money.group_indian(999) == "999"
    assert money.fmt(123456789) == "₹12,34,567.89"
    assert money.fmt(-1200) == "-₹12.00"
    assert money.plain(-5) == "-0.05"
    assert money.pct(500) == "5%" and money.pct(250) == "2.5%" and money.pct(1800) == "18%"


def test_div_round_half_away_from_zero():
    assert money.div_round(5, 2) == 3
    assert money.div_round(-5, 2) == -3
    assert money.div_round(4, 3) == 1


def test_inclusive_bill_5pct():
    b = gst.compute([gst.Line(2, 12000, 500)], inclusive=True)
    assert b.subtotal == 24000
    assert b.taxable + b.tax == 24000            # inclusive: customer pays what the menu says
    assert b.taxable == 22857 and b.cgst == 572 and b.sgst == 571
    assert b.total == 24000 and b.round_off == 0


def test_exclusive_bill_rounds_to_rupee():
    b = gst.compute([gst.Line(1, 9950, 500)], inclusive=False)
    assert b.taxable == 9950 and b.tax == 498      # 4.975 -> 4.98
    assert b.total == 10400 and b.round_off == 10400 - 10448


def test_discount_shared_and_exact():
    lines = [gst.Line(1, 10000, 500), gst.Line(1, 20000, 1800), gst.Line(3, 3333, 500)]
    b = gst.compute(lines, inclusive=False, discount_kind="pct", discount_value=1000)
    assert b.discount == 4000
    assert sum(l.discount for l in b.lines) == b.discount
    assert b.taxable == b.subtotal - b.discount
    assert set(b.by_rate) == {500, 1800}


def test_discount_capped_and_aggregator_tax_free():
    b = gst.compute([gst.Line(1, 5000, 500)], discount_kind="amt", discount_value=99999)
    assert b.discount == 5000 and b.total == 0
    b = gst.compute([gst.Line(1, 5000, 500)], tax_free=True)
    assert b.tax == 0 and b.total == 5000 and b.by_rate == {0: [5000, 0, 0]}


def test_fy_and_gstin():
    assert gst.fy_label(dt.date(2026, 12, 7)) == "2026-27"
    assert gst.fy_label(dt.date(2027, 3, 31)) == "2026-27"
    assert gst.fy_label(dt.date(2027, 4, 1)) == "2027-28"
    assert gst.gstin_valid("27AAPFU0939F1ZV")
    assert not gst.gstin_valid("27AAPFU0939F1ZX")
    assert not gst.gstin_valid("short")


def test_half_rate_labels():
    assert half_rate(500) == "2.5%" and half_rate(1800) == "9%" and half_rate(1200) == "6%"
    assert half_rate(25) == "0.125%"
