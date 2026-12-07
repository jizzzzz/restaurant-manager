"""UI smoke tests: every page builds, and a sale goes through the POS page (offscreen, no dialogs)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from restomgr.store import Store  # noqa: E402
from restomgr.ui import common  # noqa: E402
from restomgr.ui.app import PAGES, MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    app.setStyleSheet(common.STYLE)
    return app


@pytest.fixture
def window(qapp, tmp_path, monkeypatch, clock):
    monkeypatch.setenv("RESTOMGR_HOME", str(tmp_path / "home"))
    path = str(tmp_path / "ui.db")
    w = MainWindow(lambda: Store(path, clock=clock))
    w.show()
    yield w
    w.store.close()
    w.deleteLater()


def test_every_page_opens(window, qapp):
    for i, (key, _label, _locked) in enumerate(PAGES):
        window.nav.setCurrentRow(i)
        qapp.processEvents()
        assert window.stack.currentWidget() is window.pages[key]
    assert os.listdir(os.path.join(os.environ["RESTOMGR_HOME"], "backups"))    # daily backup made


def test_sale_through_pos(window, qapp, monkeypatch):
    s = window.store
    cat = s.save_category("Mains")
    dosa = s.save_item("Masala Dosa", 12000, 500, cat)
    t1 = s.save_table("T1")
    pos = window.pages["pos"]
    pos.reload()
    printed = []
    monkeypatch.setattr("restomgr.ui.pos.print_html", lambda _p, html, *_a, **_k: printed.append(html))
    pos.open_table(t1)
    pos.add_item(dosa)
    pos.add_item(dosa)
    assert pos.lines.rowCount() == 1 and pos.lines.item(0, 1).text() == "2"
    assert pos.total.text() == "₹240.00"
    pos.print_kot()
    assert printed and "KOT" in printed[-1]
    assert not pos.kot_btn.isEnabled()

    class FakePay:
        Accepted = QtWidgets.QDialog.Accepted

        def __init__(self, _parent, order):
            self.order = order
            self.print_bill = QtWidgets.QCheckBox()
            self.print_bill.setChecked(True)

        def exec(self):
            return QtWidgets.QDialog.Accepted

        def parts(self):
            return [("upi", self.order["total"], "UPI123")]

    monkeypatch.setattr("restomgr.ui.pos.PayDialog", FakePay)
    pos.pay()
    assert "TAX INVOICE" in printed[-1] or "BILL OF SUPPLY" in printed[-1]
    assert pos.order_id is None
    paid = s.orders_between("2026-12-07", "2026-12-07", "paid")
    assert len(paid) == 1 and paid[0]["total"] == 24000
    window.nav.setCurrentRow([k for k, *_ in PAGES].index("bills"))
    assert window.pages["bills"].table.rowCount() == 1
    window.nav.setCurrentRow([k for k, *_ in PAGES].index("reports"))
    assert window.pages["reports"].cards["bills"].value_label.text() == "1"


def test_pay_dialog_change(qapp, store, menu):
    from restomgr.ui.pos import PayDialog
    oid = store.open_order("takeaway")
    store.add_item(oid, menu["thali"])
    d = PayDialog(None, store.bill(oid))
    assert d.parts() == [("cash", 25000, None)]
    d.fields["cash"].setText("300")
    assert "Change to give: ₹50.00" in d.status.text()
    d.fields["cash"].setText("100")
    assert not d.bb.button(QtWidgets.QDialogButtonBox.Ok).isEnabled()
    d.fields["upi"].setText("150")
    assert d.bb.button(QtWidgets.QDialogButtonBox.Ok).isEnabled()


def test_screenshots_with_demo_data(qapp, tmp_path, monkeypatch):
    """Renders each page with the demo data; set RESTOMGR_SHOTS=folder to keep the images."""
    import datetime as dt

    from restomgr.demo import populate
    monkeypatch.setenv("RESTOMGR_HOME", str(tmp_path / "home"))
    path = str(tmp_path / "demo.db")
    s = Store(path)
    populate(s, days=10, today=dt.date(2026, 12, 7))
    s.close()
    w = MainWindow(lambda: Store(path))
    w.resize(1360, 820)
    w.show()
    out = os.environ.get("RESTOMGR_SHOTS")
    pos = w.pages["pos"]
    running = s_running = w.store.running_orders()
    if running:
        pos.select_order(s_running[0]["id"])
    for i, (key, _label, _locked) in enumerate(PAGES):
        w.nav.setCurrentRow(i)
        qapp.processEvents()
        img = w.grab()
        assert not img.isNull()
        if out:
            os.makedirs(out, exist_ok=True)
            img.save(os.path.join(out, "%d-%s.png" % (i + 1, key)))
    w.store.close()
