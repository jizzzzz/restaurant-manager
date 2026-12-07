"""Reports, menu and tables, settings and backups."""
import datetime as dt
import os

from PySide6.QtCharts import QBarCategoryAxis, QBarSeries, QBarSet, QChart, QChartView, QValueAxis
from PySide6.QtCore import QMargins, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QGridLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPlainTextEdit, QPushButton, QSpinBox, QTabWidget, QVBoxLayout,
                               QWidget)

from .. import backup, exports, gst, reports
from ..money import fmt, pct
from ..paths import backups_dir, data_dir
from ..store import ORDER_KINDS, PAY_METHODS
from .common import (ACCENT, MoneyEdit, btn_props, card, confirm, date_edit, error, fill, from_qdate, guard, h1,
                     info, nice_date, open_path, selected_data, table, to_qdate)

GST_RATES = (0, 500, 1200, 1800)


# ====================================================================== reports
class ReportsPage(QWidget):
    def __init__(self, store):
        super().__init__()
        self.store = store
        self.report = None
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addWidget(h1("Reports"))
        row.addStretch()
        self.preset = QComboBox()
        for label in ("Today", "Yesterday", "This month", "Last month", "This financial year", "Custom"):
            self.preset.addItem(label)
        self.preset.setCurrentText("This month")
        self.preset.currentTextChanged.connect(self._preset)
        self.start, self.end = date_edit(), date_edit()
        for w in (self.start, self.end):
            w.dateChanged.connect(self._custom)
        for w in (self.preset, self.start, QLabel("to"), self.end):
            row.addWidget(w)
        xb = btn_props(QPushButton("Export to Excel…"), primary=True)
        xb.clicked.connect(self.export_xlsx)
        cb = QPushButton("Export CSV…")
        cb.clicked.connect(self.export_csv)
        row.addWidget(xb)
        row.addWidget(cb)
        lay.addLayout(row)

        grid = QGridLayout()
        self.cards = {}
        for i, (key, title) in enumerate((("collected", "Collected from customers"), ("net", "Net sales (excl. GST)"),
                                          ("gst", "GST collected"), ("exp", "Expenses"), ("profit", "Profit"),
                                          ("bills", "Bills"), ("avg", "Average bill"),
                                          ("cancel", "Cancelled bills"))):
            c = card(title)
            self.cards[key] = c
            grid.addWidget(c, i // 4, i % 4)
        lay.addLayout(grid)
        self.note = QLabel()
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)

        self.tabs = QTabWidget()
        self.chart = QChartView()
        self.chart.setRenderHint(QPainter.Antialiasing)
        self.tabs.addTab(self.chart, "Daily sales vs expenses")
        self.t_gst = table(["GST rate", "Taxable value", "CGST", "SGST", "Total tax"], stretch=0, numeric=(1, 2, 3, 4))
        self.tabs.addTab(self.t_gst, "GST summary")
        self.t_mix = table(["Group", "Bills", "Amount"], stretch=0, numeric=(1, 2))
        self.tabs.addTab(self.t_mix, "Sales mix")
        self.t_items = table(["Item", "Qty", "Sales"], stretch=0, numeric=(1, 2))
        self.tabs.addTab(self.t_items, "Top items")
        self.t_exp = table(["Category", "Amount", "GST included"], stretch=0, numeric=(1, 2))
        self.tabs.addTab(self.t_exp, "Expenses by category")
        lay.addWidget(self.tabs, 1)
        self._preset("This month")

    def _preset(self, name):
        today = dt.date.fromisoformat(self.store.business_date())
        if name == "Custom":
            return
        if name == "Today":
            a = b = today.isoformat()
        elif name == "Yesterday":
            a = b = (today - dt.timedelta(days=1)).isoformat()
        elif name == "This month":
            a, b = reports.month_range(today)
        elif name == "Last month":
            a, b = reports.month_range(today.replace(day=1) - dt.timedelta(days=1))
        else:
            a, b = reports.fy_range(today)
        for w, v in ((self.start, a), (self.end, b)):
            w.blockSignals(True)
            w.setDate(to_qdate(v))
            w.blockSignals(False)
        self.refresh()

    def _custom(self):
        self.preset.blockSignals(True)
        self.preset.setCurrentText("Custom")
        self.preset.blockSignals(False)
        self.refresh()

    def refresh(self):
        a, b = from_qdate(self.start.date()), from_qdate(self.end.date())
        if a > b:
            a, b = b, a
        r = self.report = reports.build(self.store, a, b)
        vals = {"collected": fmt(r.collected), "net": fmt(r.net_sales), "gst": fmt(r.gst),
                "exp": fmt(r.expenses_total), "profit": fmt(r.profit), "bills": str(r.bills),
                "avg": fmt(r.avg_bill), "cancel": "%d · %s" % (r.cancelled, fmt(r.cancelled_value))}
        for k, v in vals.items():
            self.cards[k].value_label.setText(v)
        self.cards["profit"].value_label.setStyleSheet("color: %s;" % ("#1e7b34" if r.profit >= 0 else "#b02020"))
        self.note.setText("Profit = net sales %s + other income %s − expenses %s%s. GST is not income: it is paid to "
                          "the government." % (fmt(r.net_sales), fmt(r.other_income), fmt(r.expense_cost),
                                               " (GST on purchases left out: input tax credit)" if r.itc_eligible
                                               else " (incl. GST on purchases, no input tax credit)"))
        fill(self.t_gst, [(pct(rate), fmt(t), fmt(c), fmt(s), fmt(c + s)) for rate, t, c, s in r.gst_by_rate] +
             [("%s (sec. 9(5), GST paid by operator)" % n, fmt(v), "—", "—", "—")
              for n, (_c, v) in r.aggregator_sales.items()] +
             [("Total", fmt(sum(x[1] for x in r.gst_by_rate)), fmt(r.cgst), fmt(r.sgst), fmt(r.gst))])
        mix = [("Type: " + ORDER_KINDS.get(k, k), n, fmt(v)) for k, (n, v) in sorted(r.by_kind.items())]
        mix += [("Paid by: " + PAY_METHODS.get(k, k), "", fmt(v)) for k, v in sorted(r.by_method.items())]
        if r.other_income:
            mix.append(("Other income", "", fmt(r.other_income)))
        fill(self.t_mix, mix)
        fill(self.t_items, [(n, q, fmt(v)) for n, q, v in r.top_items])
        fill(self.t_exp, [(n, fmt(a_), fmt(g)) for n, a_, g in r.expenses_by_category])
        self._chart(r)

    def _chart(self, r):
        days = r.by_day[-62:]
        chart = QChart()
        chart.setMargins(QMargins(4, 4, 4, 4))
        chart.legend().setAlignment(Qt.AlignBottom)
        s1, s2 = QBarSet("Sales"), QBarSet("Expenses")
        s1.setColor(QColor(ACCENT))
        s2.setColor(QColor("#8a8178"))
        for _d, s, e in days:
            s1.append(s / 100)
            s2.append(e / 100)
        series = QBarSeries()
        series.append(s1)
        series.append(s2)
        chart.addSeries(series)
        ax = QBarCategoryAxis()
        ax.append([dt.date.fromisoformat(d).strftime("%d") if len(days) > 1 else nice_date(d) for d, _s, _e in days])
        ay = QValueAxis()
        top = max([1] + [max(s, e) for _d, s, e in days]) / 100
        ay.setRange(0, top * 1.05)
        ay.applyNiceNumbers()
        ay.setLabelFormat("%.0f")
        ay.setTitleText("Rupees")
        chart.addAxis(ax, Qt.AlignBottom)
        chart.addAxis(ay, Qt.AlignLeft)
        series.attachAxis(ax)
        series.attachAxis(ay)
        self.chart.setChart(chart)

    def export_xlsx(self):
        r = self.report
        path, _f = QFileDialog.getSaveFileName(self, "Export to Excel", os.path.join(
            os.path.expanduser("~"), "restaurant-%s-to-%s.xlsx" % (r.start, r.end)), "Excel workbook (*.xlsx)")
        if path:
            if not path.lower().endswith(".xlsx"):
                path += ".xlsx"
            try:
                exports.to_xlsx(self.store, r, path)
            except OSError as e:
                return error(self, "Could not save: %s" % e)
            info(self, "Saved %s" % path)

    def export_csv(self):
        folder = QFileDialog.getExistingDirectory(self, "Folder for the CSV files", os.path.expanduser("~"))
        if not folder:
            return
        r = self.report
        try:
            for title, header, rows in exports.report_sheets(self.store, r):
                name = "%s-%s-to-%s.csv" % (title.lower().replace(" ", "-"), r.start, r.end)
                exports.to_csv(rows, header, os.path.join(folder, name))
        except OSError as e:
            return error(self, "Could not save: %s" % e)
        info(self, "Saved 7 CSV files in %s" % folder)


# ====================================================================== menu & tables
class ItemDialog(QDialog):
    def __init__(self, parent, store, item=None):
        super().__init__(parent)
        self.setWindowTitle("Menu item")
        form = QFormLayout(self)
        self.name = QLineEdit(item["name"] if item else "")
        self.code = QLineEdit((item["code"] or "") if item else "")
        self.code.setPlaceholderText("optional short code for quick search")
        self.price = MoneyEdit(item["price"] if item else None)
        self.rate = QComboBox()
        for r in GST_RATES:
            self.rate.addItem(pct(r), r)
        rate = item["gst_rate"] if item else store.setting_int("default_gst_rate", 500)
        self.rate.setCurrentIndex(max(0, self.rate.findData(rate)))
        self.cat = QComboBox()
        self.cat.addItem("(none)", None)
        for c in store.categories():
            self.cat.addItem(c["name"], c["id"])
        if item:
            self.cat.setCurrentIndex(max(0, self.cat.findData(item["category_id"])))
        self.veg = QCheckBox("Vegetarian")
        self.veg.setChecked(bool(item["veg"]) if item else True)
        self.active = QCheckBox("On the menu (shown in the POS)")
        self.active.setChecked(bool(item["active"]) if item else True)
        incl = "including" if store.setting("prices_inclusive") == "1" else "excluding"
        form.addRow("Name", self.name)
        form.addRow("Price (₹, %s GST)" % incl, self.price)
        form.addRow("GST rate", self.rate)
        form.addRow("Category", self.cat)
        form.addRow("Code", self.code)
        form.addRow(self.veg)
        form.addRow(self.active)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)


class MenuPage(QWidget):
    changed = Signal()

    def __init__(self, store):
        super().__init__()
        self.store = store
        lay = QHBoxLayout(self)
        left = QVBoxLayout()
        left.addWidget(h1("Menu"))
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search items")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refresh)
        row.addWidget(self.search, 1)
        for label, fn in (("Add item…", self.add), ("Edit…", self.edit), ("Delete", self.delete),
                          ("Import CSV…", self.import_csv)):
            b = btn_props(QPushButton(label), primary=label.startswith("Add"))
            b.clicked.connect(fn)
            row.addWidget(b)
        left.addLayout(row)
        self.items = table(["Item", "Category", "Price", "GST", "Veg", "Code", "On menu"], stretch=0, numeric=(2,))
        self.items.doubleClicked.connect(lambda _i: self.edit())
        left.addWidget(self.items, 1)
        lay.addLayout(left, 3)

        right = QVBoxLayout()
        box = QGroupBox("Categories")
        v = QVBoxLayout(box)
        self.cats = QListWidget()
        v.addWidget(self.cats)
        r = QHBoxLayout()
        for label, fn in (("Add…", self.add_cat), ("Rename…", self.rename_cat), ("Delete", self.del_cat),
                          ("↑", lambda: self.move_cat(-1)), ("↓", lambda: self.move_cat(1))):
            b = QPushButton(label)
            b.clicked.connect(fn)
            r.addWidget(b)
        v.addLayout(r)
        right.addWidget(box, 1)
        box = QGroupBox("Tables")
        v = QVBoxLayout(box)
        self.tables = QListWidget()
        v.addWidget(self.tables)
        r = QHBoxLayout()
        for label, fn in (("Add…", self.add_table), ("Add several…", self.add_tables), ("Rename…", self.rename_table),
                          ("Remove", self.del_table)):
            b = QPushButton(label)
            b.clicked.connect(fn)
            r.addWidget(b)
        v.addLayout(r)
        right.addWidget(box, 1)
        lay.addLayout(right, 2)
        self.refresh()

    def refresh(self):
        rows = self.store.menu_items(search=self.search.text().strip() or None)
        fill(self.items, [(m["name"], m["category"] or "", fmt(m["price"]), pct(m["gst_rate"]),
                           "Veg" if m["veg"] else "Non-veg", m["code"] or "", "Yes" if m["active"] else "Hidden")
                          for m in rows], [m["id"] for m in rows])
        self.cats.clear()
        for c in self.store.categories():
            it = QListWidgetItem(c["name"])
            it.setData(Qt.UserRole, c["id"])
            self.cats.addItem(it)
        self.tables.clear()
        for t in self.store.tables():
            it = QListWidgetItem("%s  (%d seats)" % (t["name"], t["seats"]))
            it.setData(Qt.UserRole, dict(t))
            self.tables.addItem(it)

    def _done(self):
        self.refresh()
        self.changed.emit()

    def _save_item(self, item=None):
        d = ItemDialog(self, self.store, item)
        while d.exec() == QDialog.Accepted:
            price = d.price.value()
            if price is None:
                error(self, "Enter a valid price.")
                continue
            ok, _ = guard(self, self.store.save_item, d.name.text(), price, d.rate.currentData(), d.cat.currentData(),
                          d.code.text(), d.veg.isChecked(), d.active.isChecked(), item["id"] if item else None)
            if ok:
                return self._done()

    def add(self):
        self._save_item()

    def edit(self):
        iid = selected_data(self.items)
        if iid is not None:
            self._save_item(self.store.menu_item(iid))

    def delete(self):
        iid = selected_data(self.items)
        if iid is None:
            return
        item = self.store.menu_item(iid)
        if confirm(self, "Remove %s from the menu?" % item["name"], "Remove"):
            how = self.store.delete_item(iid)
            if how == "hidden":
                info(self, "%s is on earlier bills, so it is hidden instead of deleted." % item["name"])
            self._done()

    def import_csv(self):
        """CSV columns: name, price, category, gst (percent), veg (yes/no), code. A header row is optional."""
        import csv
        path, _f = QFileDialog.getOpenFileName(self, "Import menu", os.path.expanduser("~"), "CSV (*.csv)")
        if not path:
            return
        from ..money import to_paise
        cats = {c["name"].lower(): c["id"] for c in self.store.categories()}
        added, problems = 0, []
        with open(path, newline="", encoding="utf-8-sig") as f:
            for n, row in enumerate(csv.reader(f), start=1):
                if not row or not row[0].strip() or (n == 1 and row[0].strip().lower() == "name"):
                    continue
                row += [""] * (6 - len(row))
                try:
                    price = to_paise(row[1])
                    rate = to_paise(row[3]) if row[3].strip() else None
                    cat = row[2].strip()
                    cid = None
                    if cat:
                        cid = cats.get(cat.lower()) or self.store.save_category(cat)
                        cats[cat.lower()] = cid
                    veg = row[4].strip().lower() not in ("no", "n", "non-veg", "nonveg", "0", "false")
                    self.store.save_item(row[0], price, rate, cid, row[5], veg)
                    added += 1
                except Exception as e:      # noqa: BLE001 - report the line and keep going
                    problems.append("line %d: %s" % (n, e))
        self._done()
        info(self, "Imported %d items.%s" % (added, ("\nSkipped:\n" + "\n".join(problems[:15])) if problems else ""))

    def _cat(self):
        it = self.cats.currentItem()
        return it.data(Qt.UserRole) if it else None

    def add_cat(self):
        name, ok = QInputDialog.getText(self, "Category", "Name")
        if ok and guard(self, self.store.save_category, name)[0]:
            self._done()

    def rename_cat(self):
        cid = self._cat()
        if cid:
            name, ok = QInputDialog.getText(self, "Category", "Name", text=self.cats.currentItem().text())
            if ok and guard(self, self.store.save_category, name, cid)[0]:
                self._done()

    def del_cat(self):
        cid = self._cat()
        if cid and confirm(self, "Delete the category %s? Its items stay, without a category."
                           % self.cats.currentItem().text(), "Delete"):
            self.store.delete_category(cid)
            self._done()

    def move_cat(self, delta):
        row = self.cats.currentRow()
        ids = [self.cats.item(i).data(Qt.UserRole) for i in range(self.cats.count())]
        new = row + delta
        if row < 0 or not 0 <= new < len(ids):
            return
        ids[row], ids[new] = ids[new], ids[row]
        names = {c["id"]: c["name"] for c in self.store.categories()}
        for i, cid in enumerate(ids):
            self.store.save_category(names[cid], cid, sort=i)
        self._done()
        self.cats.setCurrentRow(new)

    def _table(self):
        it = self.tables.currentItem()
        return it.data(Qt.UserRole) if it else None

    def add_table(self):
        name, ok = QInputDialog.getText(self, "Table", "Name (e.g. T5 or Garden 2)")
        if ok:
            seats, ok = QInputDialog.getInt(self, "Table", "Seats", 4, 1, 50)
            if ok and guard(self, self.store.save_table, name, seats)[0]:
                self._done()

    def add_tables(self):
        n, ok = QInputDialog.getInt(self, "Add tables", "How many tables? They are named T1, T2, …", 10, 1, 200)
        if not ok:
            return
        have = {t["name"] for t in self.store.tables(active_only=False)}
        i, made = 1, 0
        while made < n:
            name = "T%d" % i
            if name not in have:
                self.store.save_table(name)
                made += 1
            i += 1
        self._done()

    def rename_table(self):
        t = self._table()
        if t:
            name, ok = QInputDialog.getText(self, "Table", "Name", text=t["name"])
            if ok:
                seats, ok = QInputDialog.getInt(self, "Table", "Seats", t["seats"], 1, 50)
                if ok and guard(self, self.store.save_table, name, seats, t["id"])[0]:
                    self._done()

    def del_table(self):
        t = self._table()
        if not t:
            return
        busy = [o for tt, o in self.store.table_status() if tt["id"] == t["id"] and o]
        if busy:
            return error(self, "That table has a running order.")
        if confirm(self, "Remove table %s?" % t["name"], "Remove"):
            self.store.save_table(t["name"], t["seats"], t["id"], active=False)
            self._done()


# ====================================================================== settings
class SettingsPage(QWidget):
    changed = Signal()
    restored = Signal()

    def __init__(self, store):
        super().__init__()
        self.store = store
        lay = QHBoxLayout(self)
        s = store.settings()
        left = QVBoxLayout()
        left.addWidget(h1("Settings"))
        box = QGroupBox("Restaurant (printed on bills)")
        form = QFormLayout(box)
        self.f = {}
        for key, label in (("restaurant_name", "Name"), ("phone", "Phone"), ("gstin", "GSTIN"),
                           ("fssai", "FSSAI licence no"), ("state", "State"), ("bill_footer", "Bill footer")):
            self.f[key] = QLineEdit(s.get(key, ""))
            form.addRow(label, self.f[key])
        self.f["gstin"].setMaxLength(15)
        self.address = QPlainTextEdit(s.get("address", ""))
        self.address.setMaximumHeight(70)
        form.addRow("Address", self.address)
        left.addWidget(box)

        box = QGroupBox("GST and billing")
        form = QFormLayout(box)
        self.inclusive = QCheckBox("Menu prices include GST")
        self.inclusive.setChecked(s.get("prices_inclusive") == "1")
        self.rate = QComboBox()
        for r in GST_RATES:
            self.rate.addItem(pct(r), r)
        self.rate.setCurrentIndex(max(0, self.rate.findData(int(s.get("default_gst_rate", "500")))))
        self.itc = QCheckBox("18% scheme with input tax credit (hotel restaurants)")
        self.itc.setChecked(s.get("itc_eligible") == "1")
        self.aggs = QLineEdit(s.get("aggregators", ""))
        self.aggs.setPlaceholderText("Swiggy,Zomato")
        self.day_start = QSpinBox()
        self.day_start.setRange(0, 10)
        self.day_start.setSuffix(":00")
        self.day_start.setValue(int(s.get("day_start_hour", "4")))
        self.paper = QComboBox()
        for mm in (58, 80, 210):
            self.paper.addItem({58: "58 mm thermal", 80: "80 mm thermal", 210: "A4"}[mm], mm)
        self.paper.setCurrentIndex(max(0, self.paper.findData(int(s.get("paper_width_mm", "80")))))
        self.opening = MoneyEdit(int(s.get("opening_cash", "0")))
        form.addRow(self.inclusive)
        form.addRow("Default GST rate", self.rate)
        form.addRow(self.itc)
        form.addRow("Delivery apps", self.aggs)
        form.addRow("Trading day starts at", self.day_start)
        form.addRow("Bill paper", self.paper)
        form.addRow("First opening cash (₹)", self.opening)
        left.addWidget(box)
        save = btn_props(QPushButton("Save settings"), primary=True)
        save.clicked.connect(self.save)
        left.addWidget(save)
        left.addStretch()
        lay.addLayout(left, 1)

        right = QVBoxLayout()
        right.addSpacing(36)
        box = QGroupBox("Manager PIN")
        v = QVBoxLayout(box)
        v.addWidget(QLabel("Asked for discounts, cancellations, reducing items sent to the kitchen,\n"
                           "reports, menu changes and settings. Leave empty for no PIN."))
        r = QHBoxLayout()
        b = QPushButton("Set or change PIN…")
        b.clicked.connect(self.set_pin)
        r.addWidget(b)
        r.addStretch()
        v.addLayout(r)
        right.addWidget(box)
        box = QGroupBox("Backups")
        v = QVBoxLayout(box)
        v.addWidget(QLabel("A backup is made automatically every day and when the app closes.\n"
                           "Copy the backup folder to a USB stick or cloud drive now and then."))
        self.keep = QSpinBox()
        self.keep.setRange(3, 365)
        self.keep.setValue(int(s.get("backup_keep", "30")))
        r = QHBoxLayout()
        r.addWidget(QLabel("Keep the newest"))
        r.addWidget(self.keep)
        r.addWidget(QLabel("backups"))
        r.addStretch()
        v.addLayout(r)
        self.backups = QListWidget()
        v.addWidget(self.backups)
        r = QHBoxLayout()
        for label, fn in (("Back up now", self.backup_now), ("Save a copy to…", self.backup_to),
                          ("Restore…", self.restore), ("Open folder", lambda: open_path(backups_dir()))):
            b = QPushButton(label)
            b.clicked.connect(fn)
            r.addWidget(b)
        v.addLayout(r)
        right.addWidget(box, 1)
        where = QLabel("Data folder: %s" % data_dir())
        where.setObjectName("muted")
        where.setTextInteractionFlags(Qt.TextSelectableByMouse)
        right.addWidget(where)
        lay.addLayout(right, 1)
        self.refresh_backups()

    def save(self):
        gstin = self.f["gstin"].text().strip().upper()
        if gstin and not gst.gstin_valid(gstin):
            return error(self, "That GSTIN is not valid (check the 15 characters).")
        values = {k: w.text().strip() for k, w in self.f.items()}
        values["gstin"] = gstin
        opening = self.opening.value(default=0)
        if opening is None:
            return error(self, "Check the opening cash.")
        values.update(address=self.address.toPlainText().strip(), prices_inclusive=int(self.inclusive.isChecked()),
                      default_gst_rate=self.rate.currentData(), itc_eligible=int(self.itc.isChecked()),
                      aggregators=self.aggs.text().strip(), day_start_hour=self.day_start.value(),
                      paper_width_mm=self.paper.currentData(), opening_cash=opening,
                      backup_keep=self.keep.value())
        if not values["restaurant_name"]:
            return error(self, "Enter the restaurant name.")
        self.store.set_settings(values)
        self.changed.emit()
        info(self, "Settings saved. New orders use them; existing orders keep their prices.")

    def set_pin(self):
        from PySide6.QtWidgets import QLineEdit as _LE
        pin, ok = QInputDialog.getText(self, "Manager PIN", "New PIN (4–8 digits, empty = no PIN):", _LE.Password)
        if not ok:
            return
        if pin:
            again, ok = QInputDialog.getText(self, "Manager PIN", "Type the new PIN again:", _LE.Password)
            if not ok:
                return
            if again != pin:
                return error(self, "The two PINs differ.")
        if guard(self, self.store.set_manager_pin, pin)[0]:
            info(self, "PIN set." if pin else "PIN removed.")

    def refresh_backups(self):
        self.backups.clear()
        for p in backup.listing(backups_dir()):
            it = QListWidgetItem("%s   (%d KB)" % (os.path.basename(p), max(1, os.path.getsize(p) // 1024)))
            it.setData(Qt.UserRole, p)
            self.backups.addItem(it)

    def backup_now(self):
        p = backup.make(self.store.conn, backups_dir(), self.keep.value())
        self.refresh_backups()
        info(self, "Backup saved: %s" % p)

    def backup_to(self):
        path, _f = QFileDialog.getSaveFileName(self, "Save a backup copy", os.path.join(
            os.path.expanduser("~"), "restaurant-%s.db" % dt.date.today().isoformat()), "Database (*.db)")
        if path:
            folder, name = os.path.split(path)
            tmp = backup.make(self.store.conn, folder, keep=10_000, label="copy-tmp")
            os.replace(tmp, path)
            info(self, "Saved %s" % path)

    def restore(self):
        it = self.backups.currentItem()
        path = it.data(Qt.UserRole) if it else None
        if path is None:
            path, _f = QFileDialog.getOpenFileName(self, "Restore from", backups_dir(), "Database (*.db)")
            if not path:
                return
        if not backup.check(path):
            return error(self, "That file is not a valid Restaurant Manager backup.")
        if not confirm(self, "Replace ALL current data with the backup\n%s?\n\nThe current data is kept as "
                             "restaurant.db.before-restore." % os.path.basename(path), "Restore"):
            return
        backup.make(self.store.conn, backups_dir(), self.keep.value(), label="before-restore-" +
                    dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
        live = self.store.path
        self.store.close()
        try:
            backup.restore(path, live)
        finally:
            self.restored.emit()
