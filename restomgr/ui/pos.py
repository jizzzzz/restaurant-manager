"""Point of sale: tables and running orders, menu buttons, the current order, KOT, bill and payment."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMenu, QPushButton, QScrollArea, QSpinBox, QSplitter,
                               QVBoxLayout, QWidget)

from .. import receipts
from ..money import fmt, pct, to_paise
from ..store import ORDER_KINDS
from .common import (MoneyEdit, ask_pin, btn_props, confirm, error, fill, guard, html_dialog, print_html,
                     selected_data, table)


_ICONS = {}


def _drop(widget):
    """Removes a widget now (deleteLater alone leaves it painted at its old place until the next loop)."""
    widget.hide()
    widget.setParent(None)
    widget.deleteLater()


class _ResizeArea(QScrollArea):
    def __init__(self, on_resize):
        super().__init__()
        self._on_resize = on_resize

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._on_resize()


def veg_icon(veg):
    """The Indian veg / non-veg mark: a green or brown-red square with a dot."""
    if veg not in _ICONS:
        from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
        pm = QPixmap(16, 16)
        pm.fill(Qt.transparent)
        c = QColor("#1e8a3a" if veg else "#9b2c1c")
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(c, 1.6))
        p.drawRect(1, 1, 14, 14)
        p.setBrush(c)
        p.setPen(Qt.NoPen)
        p.drawEllipse(4, 4, 8, 8)
        p.end()
        _ICONS[veg] = QIcon(pm)
    return _ICONS[veg]


def order_title(o):
    if o["kind"] == "dine_in":
        head = "Table %s" % (o["table_name"] or "?")
    elif o["kind"] == "aggregator":
        head = o["aggregator"] or "Online"
    else:
        head = ORDER_KINDS[o["kind"]]
    return "%s  ·  #%d" % (head, o["id"])


class PayDialog(QDialog):
    def __init__(self, parent, order):
        super().__init__(parent)
        self.setWindowTitle("Payment")
        self.due = order["total"]
        lay = QVBoxLayout(self)
        top = QLabel("Amount due: <b>%s</b>" % fmt(self.due))
        top.setStyleSheet("font-size: 15pt;")
        lay.addWidget(top)
        quick = QHBoxLayout()
        self.fields = {}
        form = QFormLayout()
        for key, label in (("cash", "Cash"), ("upi", "UPI"), ("card", "Card"), ("other", "Other")):
            self.fields[key] = MoneyEdit()
            self.fields[key].textChanged.connect(self._update)
            form.addRow(label, self.fields[key])
            b = QPushButton("All by %s" % label)
            b.clicked.connect(lambda _=False, k=key: self._all(k))
            quick.addWidget(b)
        self.ref = QLineEdit()
        self.ref.setPlaceholderText("UPI / card reference (optional)")
        form.addRow("Reference", self.ref)
        lay.addLayout(quick)
        lay.addLayout(form)
        self.status = QLabel()
        self.status.setStyleSheet("font-size: 13pt; font-weight: bold;")
        lay.addWidget(self.status)
        self.print_bill = QCheckBox("Print the bill")
        self.print_bill.setChecked(True)
        lay.addWidget(self.print_bill)
        self.bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.bb.button(QDialogButtonBox.Ok).setText("Settle")
        btn_props(self.bb.button(QDialogButtonBox.Ok), primary=True)
        self.bb.accepted.connect(self.accept)
        self.bb.rejected.connect(self.reject)
        lay.addWidget(self.bb)
        self._all("cash")

    def _all(self, key):
        for k, f in self.fields.items():
            f.set_value(self.due if k == key else None)
        self.fields[key].setFocus()
        self.fields[key].selectAll()

    def parts(self):
        out = []
        for k, f in self.fields.items():
            v = f.value(default=0)
            if v is None:
                return None
            if v:
                out.append((k, v, self.ref.text() if k in ("upi", "card", "other") else None))
        return out

    def _update(self):
        parts = self.parts()
        ok = parts is not None
        if not ok:
            self.status.setText("Check the amounts.")
        else:
            paid = sum(a for _k, a, _r in parts)
            if paid < self.due:
                self.status.setText("Still to pay: %s" % fmt(self.due - paid))
                ok = False
            elif paid > self.due:
                self.status.setText("Change to give: %s" % fmt(paid - self.due))
            else:
                self.status.setText("Exact amount")
        self.bb.button(QDialogButtonBox.Ok).setEnabled(ok)


class CustomerDialog(QDialog):
    def __init__(self, parent, order):
        super().__init__(parent)
        self.setWindowTitle("Customer")
        form = QFormLayout(self)
        self.name = QLineEdit(order["customer_name"] or "")
        self.phone = QLineEdit(order["customer_phone"] or "")
        self.gstin = QLineEdit(order["customer_gstin"] or "")
        self.gstin.setPlaceholderText("Only for a business customer (B2B)")
        self.gstin.setMaxLength(15)
        self.note = QLineEdit(order["note"] or "")
        form.addRow("Name", self.name)
        form.addRow("Phone", self.phone)
        form.addRow("GSTIN", self.gstin)
        form.addRow("Order note", self.note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)


class DiscountDialog(QDialog):
    def __init__(self, parent, order):
        super().__init__(parent)
        self.setWindowTitle("Discount")
        form = QFormLayout(self)
        self.kind = QComboBox()
        self.kind.addItem("Percent (%)", "pct")
        self.kind.addItem("Amount (₹)", "amt")
        self.value = QLineEdit()
        if order["discount_kind"] == "amt":
            self.kind.setCurrentIndex(1)
            self.value.setText("%.2f" % (order["discount_value"] / 100))
        elif order["discount_kind"] == "pct":
            self.value.setText(pct(order["discount_value"]).rstrip("%"))
        form.addRow("Type", self.kind)
        form.addRow("Value", self.value)
        form.addRow(QLabel("Leave empty or 0 to remove the discount."))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def result_value(self):
        """(kind, value) with value in basis points or paise; raises ValueError."""
        t = self.value.text().strip() or "0"
        v = to_paise(t)                    # percent x 100 == basis points, rupees x 100 == paise
        return self.kind.currentData(), v


class CustomItemDialog(QDialog):
    def __init__(self, parent, default_rate):
        super().__init__(parent)
        self.setWindowTitle("Open item")
        form = QFormLayout(self)
        self.name = QLineEdit()
        self.price = MoneyEdit()
        self.qty = QSpinBox()
        self.qty.setRange(1, 999)
        self.rate = QComboBox()
        for r in (0, 500, 1200, 1800):
            self.rate.addItem(pct(r), r)
        self.rate.setCurrentIndex(max(0, self.rate.findData(default_rate)))
        form.addRow("Name", self.name)
        form.addRow("Price (₹)", self.price)
        form.addRow("Quantity", self.qty)
        form.addRow("GST", self.rate)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)


class PosPage(QWidget):
    changed = Signal()            # something was sold/paid: other pages may refresh

    def __init__(self, store):
        super().__init__()
        self.store = store
        self.order_id = None
        self.category_id = None
        split = QSplitter(Qt.Horizontal)
        split.addWidget(self._left())
        split.addWidget(self._middle())
        split.addWidget(self._right())
        split.setSizes([250, 560, 420])
        split.setChildrenCollapsible(False)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.addWidget(split)
        self.reload()

    # ------------------------------------------------------------------ layout
    def _left(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 4, 0)
        lay.addWidget(QLabel("<b>New order</b>"))
        row = QHBoxLayout()
        for kind, label in (("takeaway", "Takeaway"), ("delivery", "Delivery")):
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, k=kind: self.new_order(k))
            row.addWidget(b)
        self.online_btn = QPushButton("Online ▾")
        self.online_btn.clicked.connect(self._online_menu)
        row.addWidget(self.online_btn)
        lay.addLayout(row)
        lay.addWidget(QLabel("<b>Tables</b>"))
        self.tables_box = QWidget()
        self.tables_box.setObjectName("tablesBox")
        self.tables_grid = QGridLayout(self.tables_box)
        self.tables_grid.setContentsMargins(0, 0, 0, 0)
        self.tables_grid.setSpacing(6)
        sa = QScrollArea()
        sa.setObjectName("tablesArea")
        sa.setWidgetResizable(True)
        sa.setWidget(self.tables_box)
        sa.setFrameShape(QScrollArea.NoFrame)
        sa.setStyleSheet("#tablesArea, #tablesBox { background: transparent; }")
        lay.addWidget(sa, 3)
        lay.addWidget(QLabel("<b>Running orders</b>"))
        self.running = QListWidget()
        self.running.itemClicked.connect(lambda it: self.select_order(it.data(Qt.UserRole)))
        lay.addWidget(self.running, 2)
        return w

    def _middle(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 0, 4, 0)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search menu by name or code, Enter adds the first match")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.reload_items)
        self.search.returnPressed.connect(self._add_first)
        lay.addWidget(self.search)
        self.cat_row = QHBoxLayout()
        self.cat_group = QButtonGroup(self)
        self.cat_group.setExclusive(True)
        cats = QWidget()
        cats.setLayout(self.cat_row)
        self.cat_row.setContentsMargins(0, 0, 0, 0)
        csa = QScrollArea()
        csa.setWidget(cats)
        csa.setWidgetResizable(True)
        csa.setFrameShape(QScrollArea.NoFrame)
        csa.setFixedHeight(48)
        csa.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay.addWidget(csa)
        self.items_box = QWidget()
        self.items_grid = QGridLayout(self.items_box)
        self.items_grid.setAlignment(Qt.AlignTop)
        self.items_grid.setSpacing(6)
        sa = self.items_area = _ResizeArea(self._relayout_items)
        sa.setWidgetResizable(True)
        sa.setWidget(self.items_box)
        sa.setFrameShape(QScrollArea.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay.addWidget(sa, 1)
        row = QHBoxLayout()
        b = QPushButton("+ Open item…")
        b.clicked.connect(self.custom_item)
        row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        return w

    def _right(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 0, 0, 0)
        self.title = QLabel()
        self.title.setObjectName("h1")
        self.sub = QLabel()
        self.sub.setObjectName("muted")
        lay.addWidget(self.title)
        lay.addWidget(self.sub)
        self.lines = table(["Item", "Qty", "Amount"], stretch=0, numeric=(1, 2))
        self.lines.doubleClicked.connect(lambda _i: self.change_qty(+1))
        lay.addWidget(self.lines, 1)
        row = QHBoxLayout()
        for label, fn in (("−", lambda: self.change_qty(-1)), ("+", lambda: self.change_qty(+1)),
                          ("Qty…", self.set_qty), ("Note…", self.line_note), ("Remove", self.remove_line)):
            b = QPushButton(label)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        row = QHBoxLayout()
        for label, fn in (("Discount…", self.discount), ("Customer…", self.customer), ("Move table…", self.move)):
            b = QPushButton(label)
            b.clicked.connect(fn)
            row.addWidget(b)
            if label.startswith("Move"):
                self.move_btn = b
        lay.addLayout(row)
        self.totals = QLabel()
        self.totals.setTextFormat(Qt.RichText)
        lay.addWidget(self.totals)
        self.total = QLabel()
        self.total.setObjectName("total")
        self.total.setAlignment(Qt.AlignRight)
        lay.addWidget(self.total)
        row = QHBoxLayout()
        self.kot_btn = QPushButton("KOT")
        self.kot_btn.setToolTip("Print a kitchen order ticket for items not yet sent")
        self.kot_btn.clicked.connect(self.print_kot)
        self.bill_btn = QPushButton("Print bill")
        self.bill_btn.clicked.connect(self.print_bill)
        self.pay_btn = btn_props(QPushButton("Pay"), primary=True)
        self.pay_btn.setMinimumHeight(44)
        self.pay_btn.clicked.connect(self.pay)
        row.addWidget(self.kot_btn)
        row.addWidget(self.bill_btn)
        row.addWidget(self.pay_btn, 1)
        lay.addLayout(row)
        self.cancel_btn = btn_props(QPushButton("Cancel order…"), danger=True)
        self.cancel_btn.clicked.connect(self.cancel)
        lay.addWidget(self.cancel_btn)
        return w

    # ------------------------------------------------------------------ data
    def reload(self):
        """Menu, categories or tables changed (or first show)."""
        while self.cat_row.count():
            it = self.cat_row.takeAt(0)
            if it.widget():
                self.cat_group.removeButton(it.widget())
                _drop(it.widget())
        cats = [(None, "All")] + [(c["id"], c["name"]) for c in self.store.categories()]
        if self.category_id not in [c for c, _n in cats]:
            self.category_id = None
        for cid, name in cats:
            b = QPushButton(name)
            b.setCheckable(True)
            b.setChecked(cid == self.category_id)
            b.clicked.connect(lambda _=False, c=cid: self._pick_category(c))
            self.cat_group.addButton(b)
            self.cat_row.addWidget(b)
        self.cat_row.addStretch()
        self.reload_items()
        self.refresh()

    def _pick_category(self, cid):
        self.category_id = cid
        self.reload_items()

    def _visible_items(self):
        text = self.search.text().strip()
        return self.store.menu_items(active_only=True, category_id=None if text else self.category_id,
                                     search=text or None)

    def reload_items(self):
        while self.items_grid.count():
            it = self.items_grid.takeAt(0)
            if it.widget():
                _drop(it.widget())
        items = self._visible_items()
        self._item_buttons = []
        for m in items:
            b = btn_props(QPushButton("%s\n%s" % (m["name"], fmt(m["price"]))), item=True)
            b.setIcon(veg_icon(bool(m["veg"])))
            b.setToolTip("%s · GST %s%s" % (m["category"] or "", pct(m["gst_rate"]),
                                            " · code %s" % m["code"] if m["code"] else ""))
            b.clicked.connect(lambda _=False, iid=m["id"]: self.add_item(iid))
            self._item_buttons.append(b)
        self._cols = 0
        self._relayout_items()
        if not items:
            msg = QLabel("No menu items yet. Add them under Menu & tables." if not self.search.text()
                         else "Nothing matches.")
            msg.setObjectName("muted")
            self.items_grid.addWidget(msg, 0, 0)

    def _relayout_items(self):
        cols = max(2, (self.items_area.viewport().width() - 8) // 160)
        if cols == getattr(self, "_cols", 0) or not getattr(self, "_item_buttons", None):
            return
        self._cols = cols
        for b in self._item_buttons:
            self.items_grid.removeWidget(b)
        for i, b in enumerate(self._item_buttons):
            self.items_grid.addWidget(b, i // cols, i % cols)

    def refresh(self):
        """Tables, running orders and the current order."""
        while self.tables_grid.count():
            it = self.tables_grid.takeAt(0)
            if it.widget():
                _drop(it.widget())
        for i, (t, o) in enumerate(self.store.table_status()):
            if o is None:
                state, text = "free", "%s\nfree" % t["name"]
            else:
                state = "billed" if o["status"] == "billed" else "busy"
                text = "%s\n%s" % (t["name"], fmt(o["total"], decimals=False))
            b = btn_props(QPushButton(text), table=state)
            b.clicked.connect(lambda _=False, tid=t["id"]: self.open_table(tid))
            self.tables_grid.addWidget(b, i // 3, i % 3)
        self.running.clear()
        for o in self.store.running_orders():
            if o["kind"] == "dine_in":
                continue
            it = QListWidgetItem("%s   %s%s" % (order_title(o), fmt(o["total"]),
                                                "  (billed)" if o["status"] == "billed" else ""))
            it.setData(Qt.UserRole, o["id"])
            self.running.addItem(it)
            if o["id"] == self.order_id:
                it.setSelected(True)
        self.refresh_order()

    def refresh_order(self):
        o = None
        if self.order_id:
            try:
                o = self.store.order(self.order_id)
            except Exception:
                o = None
            if o is not None and o["status"] in ("paid", "cancelled"):
                o = None
        if o is None:
            self.order_id = None
            self.title.setText("No order selected")
            self.sub.setText("Pick a table or start a takeaway, delivery or online order.")
            fill(self.lines, [])
            self.totals.setText("")
            self.total.setText("")
            for b in (self.kot_btn, self.bill_btn, self.pay_btn, self.cancel_btn, self.move_btn):
                b.setEnabled(False)
            return
        lines = self.store.order_lines(o["id"])
        self.title.setText(order_title(o))
        bits = ["Bill %s" % o["bill_no"] if o["bill_no"] else "Not billed yet", o["status"]]
        if o["customer_name"]:
            bits.append(o["customer_name"])
        self.sub.setText("  ·  ".join(bits))
        rows = []
        for l in lines:
            name = l["name"] + ("  — %s" % l["note"] if l["note"] else "")
            if l["kot_qty"] < l["qty"]:
                name += "  •"
            rows.append((name, l["qty"], fmt(l["qty"] * l["price"], symbol=False)))
        fill(self.lines, rows, [l["id"] for l in lines])
        parts = [("Subtotal", o["subtotal"])]
        if o["discount"]:
            parts.append(("Discount", -o["discount"]))
        if o["kind"] == "aggregator":
            parts.append(("GST", "paid by %s" % (o["aggregator"] or "operator")))
        else:
            parts.append(("CGST + SGST" + (" (included)" if o["prices_inclusive"] else ""), o["cgst"] + o["sgst"]))
        if o["round_off"]:
            parts.append(("Round off", o["round_off"]))
        self.totals.setText("<table width='100%'>" + "".join(
            "<tr><td>%s</td><td align='right'>%s</td></tr>" % (k, v if isinstance(v, str) else fmt(v))
            for k, v in parts) + "</table>")
        self.total.setText(fmt(o["total"]))
        has = bool(lines)
        self.kot_btn.setEnabled(any(l["kot_qty"] < l["qty"] for l in lines))
        self.bill_btn.setEnabled(has)
        self.pay_btn.setEnabled(has)
        self.cancel_btn.setEnabled(True)
        self.move_btn.setEnabled(o["kind"] == "dine_in")

    # ------------------------------------------------------------------ actions
    def select_order(self, order_id):
        self.order_id = order_id
        self.refresh()

    def _leave_empty(self):
        """Drops the current order if it never got an item (e.g. a table opened by mistake)."""
        if self.order_id:
            try:
                self.store.delete_empty(self.order_id)
            except Exception:
                pass

    def new_order(self, kind, aggregator=None):
        self._leave_empty()
        ok, oid = guard(self, self.store.open_order, kind, aggregator=aggregator)
        if ok:
            self.select_order(oid)
            self.search.setFocus()

    def _online_menu(self):
        m = QMenu(self)
        names = [n.strip() for n in self.store.setting("aggregators").split(",") if n.strip()] or ["Online"]
        for n in names:
            m.addAction(n, lambda n=n: self.new_order("aggregator", n))
        m.exec(self.online_btn.mapToGlobal(self.online_btn.rect().bottomLeft()))

    def open_table(self, table_id):
        current = self.order_id
        ok, oid = guard(self, self.store.open_order, "dine_in", table_id=table_id)
        if ok:
            if current and current != oid:
                self.order_id = current
                self._leave_empty()
            self.select_order(oid)

    def _need_order(self):
        if not self.order_id:
            self.new_order("takeaway")
        return self.order_id

    def add_item(self, item_id, qty=1):
        if self._need_order():
            ok, _ = guard(self, self.store.add_item, self.order_id, item_id, qty)
            self.refresh()

    def _add_first(self):
        items = self._visible_items()
        if items:
            self.add_item(items[0]["id"])
            self.search.clear()

    def custom_item(self):
        d = CustomItemDialog(self, self.store.setting_int("default_gst_rate", 500))
        if d.exec() == QDialog.Accepted and self._need_order():
            price = d.price.value()
            if price is None:
                return error(self, "Enter a valid price.")
            guard(self, self.store.add_custom_line, self.order_id, d.name.text(), price, d.qty.value(),
                  d.rate.currentData())
            self.refresh()

    def _line(self):
        lid = selected_data(self.lines)
        if lid is None:
            if self.lines.rowCount() == 1:
                return self.lines.item(0, 0).data(Qt.UserRole)
            error(self, "Select an item in the order first.")
        return lid

    def _line_row(self, lid):
        return next((l for l in self.store.order_lines(self.order_id) if l["id"] == lid), None)

    def _qty_down_allowed(self, line, new_qty):
        """Reducing below what the kitchen already got needs the manager PIN."""
        if new_qty < line["kot_qty"]:
            return ask_pin(self, self.store, "This item was already sent to the kitchen. Manager PIN:")
        return True

    def change_qty(self, delta):
        lid = self._line()
        line = lid and self._line_row(lid)
        if not line:
            return
        if self._qty_down_allowed(line, line["qty"] + delta):
            guard(self, self.store.set_qty, lid, line["qty"] + delta)
            row = self.lines.currentRow()
            self.refresh()
            self.lines.selectRow(min(row, self.lines.rowCount() - 1))

    def set_qty(self):
        lid = self._line()
        line = lid and self._line_row(lid)
        if not line:
            return
        q, ok = QInputDialog.getInt(self, "Quantity", line["name"], line["qty"], 0, 9999)
        if ok and self._qty_down_allowed(line, q):
            guard(self, self.store.set_qty, lid, q)
            self.refresh()

    def remove_line(self):
        lid = self._line()
        line = lid and self._line_row(lid)
        if line and self._qty_down_allowed(line, 0):
            guard(self, self.store.set_qty, lid, 0)
            self.refresh()

    def line_note(self):
        lid = self._line()
        line = lid and self._line_row(lid)
        if not line:
            return
        t, ok = QInputDialog.getText(self, "Note for the kitchen", line["name"], text=line["note"] or "")
        if ok:
            guard(self, self.store.set_line_note, lid, t)
            self.refresh()

    def discount(self):
        if not self.order_id or not ask_pin(self, self.store, "Discounts need the manager PIN."):
            return
        d = DiscountDialog(self, self.store.order(self.order_id))
        if d.exec() == QDialog.Accepted:
            try:
                kind, value = d.result_value()
            except ValueError:
                return error(self, "Enter a number.")
            guard(self, self.store.set_discount, self.order_id, kind, value)
            self.refresh()

    def customer(self):
        if not self.order_id:
            return
        d = CustomerDialog(self, self.store.order(self.order_id))
        if d.exec() == QDialog.Accepted:
            guard(self, self.store.set_customer, self.order_id, d.name.text(), d.phone.text(), d.gstin.text(),
                  d.note.text())
            self.refresh()

    def move(self):
        if not self.order_id:
            return
        free = [t for t, o in self.store.table_status() if o is None]
        if not free:
            return error(self, "There is no free table.")
        name, ok = QInputDialog.getItem(self, "Move to table", "Table", [t["name"] for t in free], 0, False)
        if ok:
            tid = next(t["id"] for t in free if t["name"] == name)
            guard(self, self.store.move_table, self.order_id, tid)
            self.refresh()

    def _paper(self):
        return self.store.setting_int("paper_width_mm", 80)

    def print_kot(self):
        if not self.order_id:
            return
        ok, items = guard(self, self.store.kot, self.order_id)
        if ok and items:
            print_html(self, receipts.kot_html(self.store.order(self.order_id), items, self.store.settings()),
                       self._paper())
        self.refresh()

    def _bill_html(self, oid):
        return receipts.bill_html(self.store.order(oid), self.store.order_lines(oid), self.store.payments(oid),
                                  self.store.settings())

    def print_bill(self):
        if not self.order_id:
            return
        ok, _o = guard(self, self.store.bill, self.order_id)
        if ok:
            self.refresh()
            html_dialog(self, "Bill", self._bill_html(self.order_id), self._paper())
            self.changed.emit()

    def pay(self):
        if not self.order_id:
            return
        oid = self.order_id
        ok, o = guard(self, self.store.bill, oid)
        if not ok:
            return
        if o["kind"] == "aggregator":
            if not confirm(self, "Mark this %s order of %s as settled by %s?"
                           % (o["aggregator"], fmt(o["total"]), o["aggregator"]), "Settle"):
                self.refresh()
                return
            ok, _ = guard(self, self.store.pay, oid, [])
            want_print = False
        else:
            d = PayDialog(self, o)
            if d.exec() != QDialog.Accepted:
                self.refresh()
                return
            ok, change = guard(self, self.store.pay, oid, d.parts())
            want_print = d.print_bill.isChecked()
            if ok and change:
                from .common import info
                info(self, "Give back %s change." % fmt(change))
        if ok:
            if want_print:
                print_html(self, self._bill_html(oid), self._paper())
            self.order_id = None
            self.changed.emit()
        self.refresh()

    def cancel(self):
        if not self.order_id:
            return
        o = self.store.order(self.order_id)
        if not o["bill_no"] and not self.store.order_lines(self.order_id):
            self.store.delete_empty(self.order_id)
            self.order_id = None
            return self.refresh()
        if not ask_pin(self, self.store, "Cancelling an order needs the manager PIN."):
            return
        reason, ok = QInputDialog.getText(self, "Cancel order", "Reason (kept in the records):")
        if ok:
            ok, _ = guard(self, self.store.cancel, self.order_id, reason)
            if ok:
                self.order_id = None
                self.changed.emit()
            self.refresh()
