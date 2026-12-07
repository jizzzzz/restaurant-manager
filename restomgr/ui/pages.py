"""Bills history, expenses and the daily cash closing."""
import datetime as dt
import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QPushButton, QVBoxLayout,
                               QWidget)

from .. import receipts
from ..money import fmt
from ..paths import receipts_dir
from ..store import EXPENSE_METHODS, ORDER_KINDS, PAY_METHODS
from .common import (MoneyEdit, ask_pin, btn_props, card, confirm, date_edit, error, fill, from_qdate, guard, h1,
                     html_dialog, info, nice_date, nice_time, open_path, selected_data, table, to_qdate)

STATUS = {"open": "Open", "billed": "Billed", "paid": "Paid", "cancelled": "Cancelled"}


class BillsPage(QWidget):
    changed = Signal()

    def __init__(self, store):
        super().__init__()
        self.store = store
        lay = QVBoxLayout(self)
        lay.addWidget(h1("Bills"))
        row = QHBoxLayout()
        today = store.business_date()
        self.start, self.end = date_edit(today), date_edit(today)
        self.status = QComboBox()
        self.status.addItem("All", None)
        for k, v in STATUS.items():
            self.status.addItem(v, k)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Bill no, customer or phone")
        self.search.setClearButtonEnabled(True)
        for w in (QLabel("From"), self.start, QLabel("to"), self.end, QLabel("Status"), self.status):
            row.addWidget(w)
        row.addWidget(self.search, 1)
        lay.addLayout(row)
        for w in (self.start, self.end):
            w.dateChanged.connect(self.refresh)
        self.status.currentIndexChanged.connect(self.refresh)
        self.search.textChanged.connect(self.refresh)
        self.table = table(["Bill no", "Date", "Time", "Type", "Customer", "Paid by", "Total", "Status"],
                           stretch=4, numeric=(6,))
        self.table.doubleClicked.connect(lambda _i: self.view())
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.summary = QLabel()
        row.addWidget(self.summary, 1)
        b = QPushButton("View / reprint")
        b.clicked.connect(self.view)
        row.addWidget(b)
        b = btn_props(QPushButton("Cancel bill…"), danger=True)
        b.clicked.connect(self.cancel)
        row.addWidget(b)
        lay.addLayout(row)
        self.refresh()

    def refresh(self):
        rows = self.store.orders_between(from_qdate(self.start.date()), from_qdate(self.end.date()),
                                         self.status.currentData(), self.search.text().strip() or None)
        out = []
        for o in rows:
            who = o["customer_name"] or ""
            kind = ORDER_KINDS.get(o["kind"], o["kind"])
            if o["kind"] == "dine_in" and o["table_name"]:
                kind += " (%s)" % o["table_name"]
            elif o["aggregator"]:
                kind = o["aggregator"]
            methods = ", ".join(PAY_METHODS.get(m, m) for m in (o["methods"] or "").split(",") if m)
            out.append((o["bill_no"] or "—", nice_date(o["business_date"]), nice_time(o["opened_at"])[-5:], kind,
                        who, methods, fmt(o["total"]), STATUS[o["status"]]))
        fill(self.table, out, [o["id"] for o in rows])
        paid = [o for o in rows if o["status"] == "paid"]
        self.summary.setText("%d paid bills · %s" % (len(paid), fmt(sum(o["total"] for o in paid))))

    def view(self):
        oid = selected_data(self.table)
        if oid is None:
            return
        o = self.store.order(oid)
        html = receipts.bill_html(o, self.store.order_lines(oid), self.store.payments(oid), self.store.settings())
        html_dialog(self, "Bill %s" % (o["bill_no"] or "#%d" % oid), html, self.store.setting_int("paper_width_mm", 80))

    def cancel(self):
        oid = selected_data(self.table)
        if oid is None:
            return
        o = self.store.order(oid)
        if o["status"] == "cancelled":
            return info(self, "That bill is already cancelled.")
        if not ask_pin(self, self.store, "Cancelling a bill needs the manager PIN."):
            return
        reason, ok = QInputDialog.getText(self, "Cancel bill", "Reason (kept in the records):")
        if ok:
            ok, _ = guard(self, self.store.cancel, oid, reason)
            if ok:
                self.changed.emit()
            self.refresh()


class ExpensesPage(QWidget):
    changed = Signal()

    def __init__(self, store):
        super().__init__()
        self.store = store
        self.editing = None
        self.receipt = None
        lay = QHBoxLayout(self)
        form_box = QGroupBox("Add an expense")
        form_box.setMaximumWidth(400)
        form = QFormLayout(form_box)
        self.date = date_edit(store.business_date())
        self.amount = MoneyEdit()
        self.gst = MoneyEdit()
        self.gst.setPlaceholderText("0.00 (from the supplier's invoice)")
        self.category = QComboBox()
        self.supplier = QComboBox()
        self.supplier.setEditable(True)
        self.supplier.setInsertPolicy(QComboBox.NoInsert)
        self.invoice = QLineEdit()
        self.method = QComboBox()
        for k, v in EXPENSE_METHODS.items():
            self.method.addItem(v, k)
        self.desc = QLineEdit()
        self.receipt_btn = QPushButton("Attach photo / PDF…")
        self.receipt_btn.clicked.connect(self.pick_receipt)
        form.addRow("Date", self.date)
        form.addRow("Amount paid (₹)", self.amount)
        form.addRow("GST included (₹)", self.gst)
        form.addRow("Category", self.category)
        form.addRow("Supplier", self.supplier)
        form.addRow("Invoice no", self.invoice)
        form.addRow("Paid by", self.method)
        form.addRow("Description", self.desc)
        form.addRow("Receipt", self.receipt_btn)
        row = QHBoxLayout()
        self.save_btn = btn_props(QPushButton("Save expense"), primary=True)
        self.save_btn.clicked.connect(self.save)
        clear = QPushButton("Clear")
        clear.clicked.connect(self.clear)
        row.addWidget(self.save_btn, 1)
        row.addWidget(clear)
        form.addRow(row)
        add_cat = QPushButton("New category…")
        add_cat.clicked.connect(self.new_category)
        form.addRow("", add_cat)
        lay.addWidget(form_box)

        right = QVBoxLayout()
        right.addWidget(h1("Expenses"))
        row = QHBoxLayout()
        first = dt.date.fromisoformat(store.business_date()).replace(day=1).isoformat()
        self.start, self.end = date_edit(first), date_edit(store.business_date())
        self.filter_cat = QComboBox()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search supplier, description, invoice")
        self.search.setClearButtonEnabled(True)
        for w in (QLabel("From"), self.start, QLabel("to"), self.end, self.filter_cat):
            row.addWidget(w)
        row.addWidget(self.search, 1)
        right.addLayout(row)
        for w in (self.start, self.end):
            w.dateChanged.connect(self.refresh)
        self.filter_cat.currentIndexChanged.connect(self.refresh)
        self.search.textChanged.connect(self.refresh)
        self.table = table(["Date", "Category", "Supplier", "Description", "Paid by", "Amount", "GST", "Receipt"],
                           stretch=3, numeric=(5, 6))
        self.table.doubleClicked.connect(lambda _i: self.edit())
        right.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.summary = QLabel()
        row.addWidget(self.summary, 1)
        for label, fn in (("Edit", self.edit), ("Open receipt", self.open_receipt), ("Delete…", self.delete)):
            b = QPushButton(label)
            b.clicked.connect(fn)
            row.addWidget(b)
        right.addLayout(row)
        lay.addLayout(right, 1)
        self.reload()

    def reload(self):
        cur = self.category.currentData()
        self.category.clear()
        self.category.addItem("(none)", None)
        self.filter_cat.blockSignals(True)
        fcur = self.filter_cat.currentData()
        self.filter_cat.clear()
        self.filter_cat.addItem("All categories", None)
        for c in self.store.expense_categories():
            self.category.addItem(c["name"], c["id"])
            self.filter_cat.addItem(c["name"], c["id"])
        self.category.setCurrentIndex(max(0, self.category.findData(cur)))
        self.filter_cat.setCurrentIndex(max(0, self.filter_cat.findData(fcur)))
        self.filter_cat.blockSignals(False)
        text = self.supplier.currentText()
        self.supplier.clear()
        self.supplier.addItem("")
        for s in self.store.suppliers():
            self.supplier.addItem(s["name"])
        self.supplier.setCurrentText(text)
        self.refresh()

    def refresh(self):
        rows = self.store.expenses_between(from_qdate(self.start.date()), from_qdate(self.end.date()),
                                           self.filter_cat.currentData(), self.search.text().strip() or None)
        fill(self.table, [(nice_date(e["date"]), e["category"] or "", e["supplier"] or "", e["description"] or "",
                           EXPENSE_METHODS.get(e["method"], e["method"]), fmt(e["amount"]),
                           fmt(e["gst"]) if e["gst"] else "", "Yes" if e["receipt"] else "") for e in rows],
             [e["id"] for e in rows])
        self.summary.setText("%d expenses · %s" % (len(rows), fmt(sum(e["amount"] for e in rows))))

    def pick_receipt(self):
        path, _f = QFileDialog.getOpenFileName(self, "Receipt", os.path.expanduser("~"),
                                               "Images or PDF (*.jpg *.jpeg *.png *.webp *.pdf);;All files (*)")
        if path:
            self.receipt = path
            self.receipt_btn.setText("Receipt: " + os.path.basename(path))

    def clear(self):
        self.editing = None
        self.receipt = None
        self.amount.clear()
        self.gst.clear()
        self.invoice.clear()
        self.desc.clear()
        self.supplier.setCurrentText("")
        self.receipt_btn.setText("Attach photo / PDF…")
        self.save_btn.setText("Save expense")

    def save(self):
        amount, gst_amount = self.amount.value(), self.gst.value(default=0)
        if amount is None or gst_amount is None:
            return error(self, "Check the amounts.")
        ok, _ = guard(self, self.store.save_expense, from_qdate(self.date.date()), amount,
                      self.category.currentData(), self.supplier.currentText(), self.desc.text(), gst_amount,
                      self.invoice.text(), self.method.currentData(), self.receipt, self.editing)
        if ok:
            self.clear()
            self.reload()
            self.changed.emit()
            self.amount.setFocus()

    def _row(self):
        eid = selected_data(self.table)
        if eid is None:
            return None
        return self.store.conn.execute("SELECT e.*, s.name AS supplier FROM expenses e LEFT JOIN suppliers s "
                                       "ON s.id = e.supplier_id WHERE e.id = ?", (eid,)).fetchone()

    def edit(self):
        e = self._row()
        if e is None:
            return
        self.editing = e["id"]
        self.date.setDate(to_qdate(e["date"]))
        self.amount.set_value(e["amount"])
        self.gst.set_value(e["gst"] or None)
        self.category.setCurrentIndex(max(0, self.category.findData(e["category_id"])))
        self.supplier.setCurrentText(e["supplier"] or "")
        self.invoice.setText(e["invoice_no"] or "")
        self.method.setCurrentIndex(max(0, self.method.findData(e["method"])))
        self.desc.setText(e["description"] or "")
        self.receipt = None
        self.receipt_btn.setText("Replace receipt…" if e["receipt"] else "Attach photo / PDF…")
        self.save_btn.setText("Save changes")

    def open_receipt(self):
        e = self._row()
        if e is None or not e["receipt"]:
            return info(self, "This expense has no receipt attached.")
        path = os.path.join(receipts_dir(), e["receipt"])
        if not os.path.exists(path):
            return error(self, "The receipt file is missing: %s" % path)
        open_path(path)

    def delete(self):
        e = self._row()
        if e is None:
            return
        if confirm(self, "Delete this expense of %s?" % fmt(e["amount"]), "Delete"):
            self.store.delete_expense(e["id"])
            self.refresh()
            self.changed.emit()

    def new_category(self):
        name, ok = QInputDialog.getText(self, "Expense category", "Name")
        if ok:
            ok, cid = guard(self, self.store.save_expense_category, name)
            if ok:
                self.reload()
                self.category.setCurrentIndex(self.category.findData(cid))


class DayPage(QWidget):
    """Today's takings by payment type, other income and the cash count at closing."""
    changed = Signal()

    def __init__(self, store):
        super().__init__()
        self.store = store
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addWidget(h1("Day closing"))
        row.addStretch()
        self.date = date_edit(store.business_date())
        self.date.dateChanged.connect(self.refresh)
        row.addWidget(QLabel("Trading day"))
        row.addWidget(self.date)
        lay.addLayout(row)
        cards = QGridLayout()
        self.cards = {}
        for i, (key, title) in enumerate((("sales", "Sales (bills)"), ("bills", "Bills"), ("cash", "Cash"),
                                          ("upi", "UPI"), ("card", "Card"), ("agg", "Aggregators"),
                                          ("income", "Other income"), ("exp", "Expenses"))):
            c = card(title)
            self.cards[key] = c
            cards.addWidget(c, i // 4, i % 4)
        lay.addLayout(cards)

        mid = QHBoxLayout()
        box = QGroupBox("Cash in the drawer")
        form = QFormLayout(box)
        self.lab = {k: QLabel() for k in ("opening", "cash_in", "cash_out", "expected", "status")}
        form.addRow("Opening cash", self.lab["opening"])
        form.addRow("+ Cash taken (sales and other income)", self.lab["cash_in"])
        form.addRow("− Cash expenses", self.lab["cash_out"])
        form.addRow("<b>Expected in drawer</b>", self.lab["expected"])
        self.counted = MoneyEdit()
        self.counted.setPlaceholderText("count the cash")
        self.note = QLineEdit()
        form.addRow("Counted cash (₹)", self.counted)
        form.addRow("Note", self.note)
        self.close_btn = btn_props(QPushButton("Close the day"), primary=True)
        self.close_btn.clicked.connect(self.close_day)
        form.addRow(self.close_btn)
        form.addRow(self.lab["status"])
        mid.addWidget(box, 1)

        box = QGroupBox("Other income (sales outside the POS, e.g. catering)")
        v = QVBoxLayout(box)
        r = QHBoxLayout()
        self.inc_amount = MoneyEdit()
        self.inc_method = QComboBox()
        for k, name in PAY_METHODS.items():
            if k != "aggregator":
                self.inc_method.addItem(name, k)
        self.inc_desc = QLineEdit()
        self.inc_desc.setPlaceholderText("Description")
        add = QPushButton("Add")
        add.clicked.connect(self.add_income)
        for w in (self.inc_amount, self.inc_method, self.inc_desc, add):
            r.addWidget(w)
        v.addLayout(r)
        self.income = table(["Description", "Paid by", "Amount"], stretch=0, numeric=(2,))
        v.addWidget(self.income)
        b = QPushButton("Delete selected")
        b.clicked.connect(self.delete_income)
        v.addWidget(b, 0, Qt.AlignRight)
        mid.addWidget(box, 1)
        lay.addLayout(mid, 1)
        self.refresh()

    def _day(self):
        return from_qdate(self.date.date())

    def refresh(self):
        s = self.store.day_summary(self._day())
        bm = s["by_method"]
        vals = {"sales": fmt(s["sales_total"]), "bills": "%d  (%d cancelled)" % (s["bills"], s["cancelled"]),
                "cash": fmt(bm.get("cash", 0)), "upi": fmt(bm.get("upi", 0)), "card": fmt(bm.get("card", 0) +
                                                                                       bm.get("other", 0)),
                "agg": fmt(bm.get("aggregator", 0)), "income": fmt(s["total_income"]),
                "exp": fmt(s["total_expenses"])}
        for k, v in vals.items():
            self.cards[k].value_label.setText(v)
        self.lab["opening"].setText(fmt(s["opening_cash"]))
        self.lab["cash_in"].setText(fmt(s["cash_in"]))
        self.lab["cash_out"].setText(fmt(s["cash_out"]))
        self.lab["expected"].setText("<b>%s</b>" % fmt(s["expected_cash"]))
        c = s["closing"]
        if c:
            diff = c["difference"]
            word = "exact" if diff == 0 else ("over by %s" % fmt(diff) if diff > 0 else "short by %s" % fmt(-diff))
            self.lab["status"].setText("Closed at %s: counted %s, %s." % (nice_time(c["closed_at"]),
                                                                          fmt(c["counted_cash"]), word))
            self.close_btn.setText("Close again (update)")
        else:
            self.lab["status"].setText("%d order(s) still running." % s["running"] if s["running"] else "Not closed yet.")
            self.close_btn.setText("Close the day")
        rows = self.store.income_between(self._day(), self._day())
        fill(self.income, [(r["description"] or "", PAY_METHODS.get(r["method"], r["method"]), fmt(r["amount"]))
                           for r in rows], [r["id"] for r in rows])

    def close_day(self):
        counted = self.counted.value()
        if counted is None:
            return error(self, "Enter the cash you counted.")
        ok, diff = guard(self, self.store.close_day, self._day(), counted, self.note.text())
        if ok:
            self.counted.clear()
            self.note.clear()
            self.refresh()
            msg = "The cash matches." if diff == 0 else ("The drawer is %s %s." % (
                "over by" if diff > 0 else "short by", fmt(abs(diff))))
            info(self, "Day closed. " + msg)
            self.changed.emit()

    def add_income(self):
        a = self.inc_amount.value()
        if a is None:
            return error(self, "Enter an amount.")
        ok, _ = guard(self, self.store.add_income, self._day(), self.inc_method.currentData(), a,
                      self.inc_desc.text())
        if ok:
            self.inc_amount.clear()
            self.inc_desc.clear()
            self.refresh()
            self.changed.emit()

    def delete_income(self):
        iid = selected_data(self.income)
        if iid is not None and confirm(self, "Delete this income entry?", "Delete"):
            self.store.delete_income(iid)
            self.refresh()
            self.changed.emit()
