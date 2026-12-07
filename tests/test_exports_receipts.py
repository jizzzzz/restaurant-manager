import csv

from openpyxl import load_workbook

from restomgr import exports, receipts, reports


def _sample(store, menu):
    store.set_settings({"gstin": "27AAPFU0939F1ZV", "restaurant_name": "Annapurna <Cafe>"})
    a = store.open_order("takeaway")
    store.add_item(a, menu["dosa"], 2, note="no onion")
    store.add_item(a, menu["water"])
    store.set_customer(a, "Ravi", "98xxxxxx01")
    store.pay(a, [("cash", 30000, None)])
    store.save_expense("2026-12-07", 20000, supplier="Veg Mart", gst_amount=0)
    return a


def test_xlsx_export(store, menu, tmp_path):
    _sample(store, menu)
    r = reports.build(store, "2026-12-01", "2026-12-31")
    path = tmp_path / "r.xlsx"
    exports.to_xlsx(store, r, str(path))
    wb = load_workbook(path)
    assert wb.sheetnames == ["Summary", "GST", "Daily", "Expenses by category", "Top items", "Bills", "Expenses"]
    bills = list(wb["Bills"].iter_rows(values_only=True))
    assert bills[1][0] == "2026-27/000001" and bills[1][10] == 260.0
    assert wb["Summary"]["B6"].value == r.net_sales / 100


def test_csv_export_has_bom(tmp_path):
    p = tmp_path / "x.csv"
    exports.to_csv([("₹ item", 1.5)], ["Name", "Value"], str(p))
    raw = p.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert list(csv.reader(open(p, encoding="utf-8-sig"))) == [["Name", "Value"], ["₹ item", "1.5"]]


def test_bill_html(store, menu):
    a = _sample(store, menu)
    html = receipts.bill_html(store.order(a), store.order_lines(a), store.payments(a), store.settings())
    assert "TAX INVOICE" in html and "Annapurna &lt;Cafe&gt;" in html
    assert "2026-27/000001" in html and "no onion" in html and "Paid by Cash" in html
    assert "₹260.00" in html


def test_aggregator_bill_is_bill_of_supply_and_kot(store, menu):
    o = store.open_order("aggregator", aggregator="Swiggy")
    store.add_item(o, menu["thali"])
    store.pay(o, [])
    html = receipts.bill_html(store.order(o), store.order_lines(o), store.payments(o), store.settings())
    assert "BILL OF SUPPLY" in html and "9(5)" in html
    kot = receipts.kot_html(store.order(o), [("Veg Thali", 1, "extra rice")], store.settings())
    assert "KOT" in kot and "Swiggy" in kot and "extra rice" in kot
