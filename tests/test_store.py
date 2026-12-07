import datetime as dt

import pytest

from restomgr import backup, reports
from restomgr.store import Store, StoreError


def test_takeaway_order_bill_and_cash_change(store, menu):
    oid = store.open_order("takeaway")
    store.add_item(oid, menu["dosa"], 2)
    store.add_item(oid, menu["dosa"])                       # merges into the same line
    assert [l["qty"] for l in store.order_lines(oid)] == [3]
    o = store.bill(oid)
    assert o["bill_no"] == "2026-27/000001" and o["status"] == "billed" and o["total"] == 36000
    change = store.pay(oid, [("cash", 50000, None)])
    assert change == 14000
    assert [(p["method"], p["amount"]) for p in store.payments(oid)] == [("cash", 36000)]
    with pytest.raises(StoreError):
        store.add_item(oid, menu["dosa"])


def test_bill_numbers_are_sequential_and_kept(store, menu):
    a = store.open_order("takeaway"); store.add_item(a, menu["thali"])
    b = store.open_order("takeaway"); store.add_item(b, menu["thali"])
    assert store.bill(a)["bill_no"].endswith("000001")
    assert store.bill(b)["bill_no"].endswith("000002")
    store.add_item(a, menu["water"])                         # change after billing -> open again
    assert store.order(a)["status"] == "open"
    assert store.bill(a)["bill_no"].endswith("000001")       # keeps its number


def test_split_payment_and_short_payment(store, menu):
    oid = store.open_order("takeaway")
    store.add_item(oid, menu["thali"], 2)                    # 500.00
    with pytest.raises(StoreError, match="short"):
        store.pay(oid, [("upi", 20000, "ref")])
    with pytest.raises(StoreError, match="Only cash"):
        store.pay(oid, [("card", 60000, None)])
    assert store.pay(oid, [("upi", 30000, "U1"), ("cash", 25000, None)]) == 5000
    assert sorted((p["method"], p["amount"]) for p in store.payments(oid)) == [("cash", 20000), ("upi", 30000)]


def test_dine_in_table_reuse_and_move(store, menu):
    t1, t2 = store.save_table("T1"), store.save_table("T2")
    with pytest.raises(StoreError):
        store.open_order("dine_in")
    oid = store.open_order("dine_in", table_id=t1)
    assert store.open_order("dine_in", table_id=t1) == oid
    other = store.open_order("dine_in", table_id=t2)
    with pytest.raises(StoreError, match="already"):
        store.move_table(oid, t2)
    assert store.delete_empty(other)
    store.move_table(oid, t2)
    status = {t["name"]: (o["id"] if o else None) for t, o in store.table_status()}
    assert status == {"T1": None, "T2": oid}


def test_kot_sends_only_new_quantities(store, menu):
    oid = store.open_order("takeaway")
    store.add_item(oid, menu["dosa"], 2, note="less spicy")
    assert store.kot(oid) == [("Masala Dosa", 2, "less spicy")]
    assert store.kot(oid) == []
    store.add_item(oid, menu["dosa"], 1, note="less spicy")
    store.add_item(oid, menu["water"])
    assert store.kot(oid) == [("Masala Dosa", 1, "less spicy"), ("Mineral Water", 1, None)]


def test_aggregator_order_is_tax_free_and_paid_by_operator(store, menu):
    oid = store.open_order("aggregator", aggregator="Swiggy")
    store.add_item(oid, menu["thali"])
    store.pay(oid, [("cash", 1, None)])                     # ignored: the operator pays
    o = store.order(oid)
    assert o["cgst"] == o["sgst"] == 0 and o["total"] == 25000
    assert [(p["method"], p["reference"]) for p in store.payments(oid)] == [("aggregator", "Swiggy")]


def test_cancel_needs_reason_and_removes_payments(store, menu):
    oid = store.open_order("takeaway")
    store.add_item(oid, menu["dosa"])
    store.pay(oid, [("cash", 12000, None)])
    with pytest.raises(StoreError):
        store.cancel(oid, " ")
    store.cancel(oid, "Customer complaint")
    assert store.order(oid)["status"] == "cancelled" and store.payments(oid) == []


def test_discount_validation(store, menu):
    oid = store.open_order("takeaway")
    store.add_item(oid, menu["thali"])
    with pytest.raises(StoreError):
        store.set_discount(oid, "pct", 10001)
    store.set_discount(oid, "pct", 1000)
    assert store.order(oid)["discount"] == 2500 and store.order(oid)["total"] == 22500


def test_business_date_before_day_start(store, clock, menu):
    clock.now = dt.datetime(2026, 12, 8, 1, 30)
    assert store.business_date() == "2026-12-07"
    clock.now = dt.datetime(2026, 12, 8, 4, 0)
    assert store.business_date() == "2026-12-08"


def test_expenses_and_suppliers(store, tmp_path):
    cats = {c["name"]: c["id"] for c in store.expense_categories()}
    receipt = tmp_path / "bill.jpg"
    receipt.write_bytes(b"\xff\xd8 fake")
    eid = store.save_expense("2026-12-07", 118000, cats["Dairy"], supplier="Amul Dairy",
                             gst_amount=18000, invoice_no="A-1", method="upi", receipt_file=str(receipt))
    store.save_expense("2026-12-07", 50000, cats["Rent"], supplier="amul dairy")   # same supplier, any case
    assert len(store.suppliers()) == 1
    rows = store.expenses_between("2026-12-01", "2026-12-31")
    assert {r["id"] for r in rows} >= {eid}
    assert rows[-1]["receipt"].endswith(".jpg")
    with pytest.raises(StoreError):
        store.save_expense("2026-12-07", 1000, gst_amount=2000)
    with pytest.raises(StoreError):
        store.save_expense("2026-12-07", 0)


def test_day_summary_and_closing(store, menu):
    store.set_settings({"opening_cash": "100000"})
    a = store.open_order("takeaway"); store.add_item(a, menu["thali"])
    store.pay(a, [("cash", 25000, None)])
    b = store.open_order("takeaway"); store.add_item(b, menu["dosa"])
    store.pay(b, [("upi", 12000, "x")])
    store.save_expense("2026-12-07", 5000, method="cash")
    store.add_income("2026-12-07", "cash", 3000, "Catering advance")
    running = store.open_order("takeaway"); store.add_item(running, menu["dosa"])
    s = store.day_summary("2026-12-07")
    assert s["bills"] == 2 and s["sales_total"] == 37000 and s["running"] == 1
    assert s["expected_cash"] == 100000 + 25000 + 3000 - 5000
    with pytest.raises(StoreError, match="running"):
        store.close_day("2026-12-07", 123000)
    store.cancel(running, "test")
    assert store.close_day("2026-12-07", 122500) == -500
    assert store.day_summary("2026-12-08")["opening_cash"] == 122500


def test_manager_pin(store):
    assert store.check_pin("anything")
    with pytest.raises(StoreError):
        store.set_manager_pin("12")
    store.set_manager_pin("4321")
    assert store.pin_required() and store.check_pin("4321") and not store.check_pin("1234")
    assert "4321" not in store.setting("manager_pin")


def test_delete_item_used_on_bill_is_hidden(store, menu):
    oid = store.open_order("takeaway")
    store.add_item(oid, menu["dosa"])
    assert store.delete_item(menu["dosa"]) == "hidden"
    assert store.delete_item(menu["water"]) == "deleted"
    assert [m["name"] for m in store.menu_items(active_only=True)] == ["Veg Thali"]


def test_report_profit_and_gst(store, menu):
    a = store.open_order("takeaway"); store.add_item(a, menu["thali"], 2)       # 500 incl. 5%
    store.pay(a, [("cash", 50000, None)])
    s = store.open_order("aggregator", aggregator="Zomato"); store.add_item(s, menu["dosa"])
    store.pay(s, [])
    c = store.open_order("takeaway"); store.add_item(c, menu["dosa"]); store.bill(c)
    store.cancel(c, "wrong order")
    store.save_expense("2026-12-07", 11800, gst_amount=1800)
    r = reports.build(store, "2026-12-01", "2026-12-31")
    assert r.bills == 2 and r.collected == 62000
    assert r.net_sales == 47619 + 12000
    assert r.cancelled == 1 and r.cancelled_value == 12000
    assert r.gst_by_rate == [(500, 47619, 1191, 1190)]
    assert r.aggregator_sales == {"Zomato": [1, 12000]}
    assert r.profit == r.net_sales - 11800
    store.set_settings({"itc_eligible": "1"})
    assert reports.build(store, "2026-12-01", "2026-12-31").profit == r.net_sales - 10000
    assert len(r.by_day) == 31 and r.by_day[6] == ("2026-12-07", 62000, 11800)
    assert reports.month_range(dt.date(2027, 2, 10)) == ("2027-02-01", "2027-02-28")
    assert reports.fy_range(dt.date(2027, 1, 1)) == ("2026-04-01", "2027-03-31")


def test_backup_restore_roundtrip(store, menu, tmp_path):
    folder = tmp_path / "bk"
    p = backup.make(store.conn, str(folder), keep=2)
    assert backup.check(p)
    assert backup.daily(store.conn, str(folder)) is None       # today's exists
    for i in range(3):
        backup.make(store.conn, str(folder), keep=2, label="x%d" % i)
    assert len(backup.listing(str(folder))) == 2
    p = backup.listing(str(folder))[0]
    store.save_item("Added later", 100)
    live = store.path
    store.close()
    backup.restore(p, live)
    s2 = Store(live)
    try:
        assert "Added later" not in [m["name"] for m in s2.menu_items()]
    finally:
        s2.close()
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database")
    with pytest.raises(ValueError):
        backup.restore(str(bad), live)


def test_newer_schema_refused(tmp_path):
    import sqlite3
    p = str(tmp_path / "new.db")
    c = sqlite3.connect(p)
    c.execute("PRAGMA user_version = 99")
    c.close()
    with pytest.raises(RuntimeError):
        Store(p)
