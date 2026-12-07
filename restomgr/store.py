"""Business logic on top of the database: menu, orders (POS), payments, expenses, daily closing.

Everything here is plain Python (no Qt) so it can be tested directly. Money is integer paise.
"""
import datetime as dt
import hashlib
import hmac
import os
import shutil
import sqlite3

from . import db, gst
from .db import transaction

ORDER_KINDS = {"dine_in": "Dine-in", "takeaway": "Takeaway", "delivery": "Delivery",
               "aggregator": "Online (aggregator)"}
PAY_METHODS = {"cash": "Cash", "upi": "UPI", "card": "Card", "aggregator": "Aggregator",
               "other": "Other"}
EXPENSE_METHODS = {"cash": "Cash", "upi": "UPI", "card": "Card", "bank": "Bank transfer",
                   "cheque": "Cheque"}


class StoreError(Exception):
    """A request the user can fix (shown as a message, not a crash)."""


def _now():
    return dt.datetime.now().replace(microsecond=0)


class Store:
    def __init__(self, path, clock=_now):
        self.path = path
        self.clock = clock
        self.conn = db.connect(path)
        self._settings = None

    def close(self):
        self.conn.close()

    # ------------------------------------------------------------------ settings
    def settings(self):
        if self._settings is None:
            self._settings = {r["key"]: r["value"] for r in self.conn.execute("SELECT key, value FROM settings")}
        return dict(self._settings)

    def setting(self, key, default=""):
        return self.settings().get(key, default)

    def setting_int(self, key, default=0):
        try:
            return int(self.setting(key, str(default)))
        except ValueError:
            return default

    def set_settings(self, values):
        with transaction(self.conn):
            self.conn.executemany("INSERT INTO settings(key, value) VALUES (?, ?) "
                                  "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                                  [(k, str(v)) for k, v in values.items()])
        self._settings = None

    def set_manager_pin(self, pin):
        if not pin:
            self.set_settings({"manager_pin": ""})
            return
        if not (pin.isdigit() and 4 <= len(pin) <= 8):
            raise StoreError("The PIN must be 4 to 8 digits.")
        salt = os.urandom(16)
        h = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, 100_000)
        self.set_settings({"manager_pin": salt.hex() + ":" + h.hex()})

    def pin_required(self):
        return bool(self.setting("manager_pin"))

    def check_pin(self, pin):
        stored = self.setting("manager_pin")
        if not stored:
            return True
        try:
            salt_hex, h_hex = stored.split(":")
            got = hashlib.pbkdf2_hmac("sha256", (pin or "").encode(), bytes.fromhex(salt_hex), 100_000)
        except ValueError:
            return False
        return hmac.compare_digest(got.hex(), h_hex)

    # ------------------------------------------------------------------ time
    def business_date(self, when=None):
        """The trading day: sales after midnight but before day_start_hour count for yesterday."""
        when = when or self.clock()
        if when.hour < self.setting_int("day_start_hour", 4):
            when -= dt.timedelta(days=1)
        return when.date().isoformat()

    def _stamp(self):
        return self.clock().isoformat(timespec="seconds")

    # ------------------------------------------------------------------ menu
    def categories(self):
        return self.conn.execute("SELECT * FROM categories ORDER BY sort, name").fetchall()

    def save_category(self, name, cat_id=None, sort=None):
        name = (name or "").strip()
        if not name:
            raise StoreError("Enter a category name.")
        try:
            with transaction(self.conn):
                if cat_id:
                    self.conn.execute("UPDATE categories SET name = ?, sort = COALESCE(?, sort) WHERE id = ?",
                                      (name, sort, cat_id))
                    return cat_id
                if sort is None:
                    sort = self.conn.execute("SELECT COALESCE(MAX(sort), 0) + 1 FROM categories").fetchone()[0]
                return self.conn.execute("INSERT INTO categories(name, sort) VALUES (?, ?)",
                                         (name, sort)).lastrowid
        except sqlite3.IntegrityError:
            raise StoreError("A category called %r already exists." % name) from None

    def delete_category(self, cat_id):
        with transaction(self.conn):
            self.conn.execute("DELETE FROM categories WHERE id = ?", (cat_id,))

    def menu_items(self, active_only=False, category_id=None, search=None):
        sql = ("SELECT m.*, c.name AS category FROM menu_items m "
               "LEFT JOIN categories c ON c.id = m.category_id WHERE 1=1")
        args = []
        if active_only:
            sql += " AND m.active = 1"
        if category_id:
            sql += " AND m.category_id = ?"
            args.append(category_id)
        if search:
            sql += " AND (m.name LIKE ? OR m.code LIKE ?)"
            args += ["%" + search + "%", search + "%"]
        sql += " ORDER BY c.sort, c.name, m.sort, m.name"
        return self.conn.execute(sql, args).fetchall()

    def menu_item(self, item_id):
        return self.conn.execute("SELECT * FROM menu_items WHERE id = ?", (item_id,)).fetchone()

    def save_item(self, name, price, gst_rate=None, category_id=None, code=None, veg=True,
                  active=True, item_id=None):
        name = (name or "").strip()
        if not name:
            raise StoreError("Enter the item name.")
        if price is None or price < 0:
            raise StoreError("Enter a price of zero or more.")
        if gst_rate is None:
            gst_rate = self.setting_int("default_gst_rate", 500)
        if not 0 <= gst_rate <= 2800:
            raise StoreError("GST rate must be between 0% and 28%.")
        row = (category_id, name, (code or "").strip() or None, price, gst_rate, int(bool(veg)),
               int(bool(active)))
        with transaction(self.conn):
            if item_id:
                self.conn.execute("UPDATE menu_items SET category_id=?, name=?, code=?, price=?, gst_rate=?, "
                                  "veg=?, active=? WHERE id=?", row + (item_id,))
                return item_id
            return self.conn.execute("INSERT INTO menu_items(category_id, name, code, price, gst_rate, veg, active) "
                                     "VALUES (?,?,?,?,?,?,?)", row).lastrowid

    def delete_item(self, item_id):
        """Items already on bills are only hidden, so old bills stay intact."""
        with transaction(self.conn):
            used = self.conn.execute("SELECT 1 FROM order_lines WHERE item_id = ? LIMIT 1", (item_id,)).fetchone()
            if used:
                self.conn.execute("UPDATE menu_items SET active = 0 WHERE id = ?", (item_id,))
                return "hidden"
            self.conn.execute("DELETE FROM menu_items WHERE id = ?", (item_id,))
            return "deleted"

    # ------------------------------------------------------------------ tables
    def tables(self, active_only=True):
        sql = "SELECT * FROM dining_tables" + (" WHERE active = 1" if active_only else "") + " ORDER BY sort, id"
        return self.conn.execute(sql).fetchall()

    def save_table(self, name, seats=4, table_id=None, active=True):
        name = (name or "").strip()
        if not name:
            raise StoreError("Enter a table name.")
        try:
            with transaction(self.conn):
                if table_id:
                    self.conn.execute("UPDATE dining_tables SET name=?, seats=?, active=? WHERE id=?",
                                      (name, seats, int(active), table_id))
                    return table_id
                sort = self.conn.execute("SELECT COALESCE(MAX(sort), 0) + 1 FROM dining_tables").fetchone()[0]
                return self.conn.execute("INSERT INTO dining_tables(name, seats, active, sort) VALUES (?,?,?,?)",
                                         (name, seats, int(active), sort)).lastrowid
        except sqlite3.IntegrityError:
            raise StoreError("A table called %r already exists." % name) from None

    def table_status(self):
        """[(table row, running order row or None)] for the floor view."""
        running = {r["table_id"]: r for r in self.conn.execute(
            "SELECT * FROM orders WHERE kind = 'dine_in' AND status IN ('open','billed')")}
        return [(t, running.get(t["id"])) for t in self.tables()]

    # ------------------------------------------------------------------ orders
    def open_order(self, kind="takeaway", table_id=None, aggregator=None):
        if kind not in ORDER_KINDS:
            raise StoreError("Unknown order type.")
        if kind == "dine_in" and not table_id:
            raise StoreError("Choose a table for a dine-in order.")
        if kind == "aggregator" and not (aggregator or "").strip():
            raise StoreError("Choose the delivery app for an online order.")
        with transaction(self.conn):
            if kind == "dine_in":
                busy = self.conn.execute("SELECT id FROM orders WHERE table_id = ? AND status IN ('open','billed')",
                                         (table_id,)).fetchone()
                if busy:
                    return busy["id"]                       # the table's running order
            return self.conn.execute(
                "INSERT INTO orders(kind, table_id, aggregator, opened_at, business_date, prices_inclusive) "
                "VALUES (?,?,?,?,?,?)",
                (kind, table_id if kind == "dine_in" else None,
                 aggregator.strip() if kind == "aggregator" else None,
                 self._stamp(), self.business_date(), self.setting_int("prices_inclusive", 1))).lastrowid

    def order(self, order_id):
        o = self.conn.execute("SELECT o.*, t.name AS table_name FROM orders o "
                              "LEFT JOIN dining_tables t ON t.id = o.table_id WHERE o.id = ?",
                              (order_id,)).fetchone()
        if o is None:
            raise StoreError("That order no longer exists.")
        return o

    def order_lines(self, order_id):
        return self.conn.execute("SELECT * FROM order_lines WHERE order_id = ? ORDER BY id", (order_id,)).fetchall()

    def payments(self, order_id):
        return self.conn.execute("SELECT * FROM payments WHERE order_id = ? ORDER BY id", (order_id,)).fetchall()

    def _editable(self, order_id):
        o = self.order(order_id)
        if o["status"] in ("paid", "cancelled"):
            raise StoreError("This order is %s and can no longer be changed." % o["status"])
        return o

    def _touch(self, order_id):
        """Any change after billing sends the order back to 'open' (it is billed again)."""
        self.conn.execute("UPDATE orders SET status = 'open' WHERE id = ? AND status = 'billed'", (order_id,))
        self.recalc(order_id)

    def add_item(self, order_id, item_id, qty=1, note=None):
        if qty <= 0:
            raise StoreError("Quantity must be at least 1.")
        with transaction(self.conn):
            self._editable(order_id)
            item = self.menu_item(item_id)
            if item is None:
                raise StoreError("That menu item no longer exists.")
            note = (note or "").strip() or None
            same = self.conn.execute(
                "SELECT id FROM order_lines WHERE order_id = ? AND item_id = ? AND price = ? "
                "AND gst_rate = ? AND COALESCE(note, '') = COALESCE(?, '')",
                (order_id, item_id, item["price"], item["gst_rate"], note)).fetchone()
            if same:
                self.conn.execute("UPDATE order_lines SET qty = qty + ? WHERE id = ?", (qty, same["id"]))
                line_id = same["id"]
            else:
                line_id = self.conn.execute(
                    "INSERT INTO order_lines(order_id, item_id, name, qty, price, gst_rate, note) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (order_id, item_id, item["name"], qty, item["price"], item["gst_rate"], note)).lastrowid
            self._touch(order_id)
            return line_id

    def add_custom_line(self, order_id, name, price, qty=1, gst_rate=None):
        """An open item (not on the menu), e.g. 'Extra cheese'."""
        name = (name or "").strip()
        if not name or price is None or price < 0 or qty <= 0:
            raise StoreError("Enter a name, a price and a quantity.")
        if gst_rate is None:
            gst_rate = self.setting_int("default_gst_rate", 500)
        with transaction(self.conn):
            self._editable(order_id)
            line_id = self.conn.execute(
                "INSERT INTO order_lines(order_id, item_id, name, qty, price, gst_rate) VALUES (?,?,?,?,?,?)",
                (order_id, None, name, qty, price, gst_rate)).lastrowid
            self._touch(order_id)
            return line_id

    def set_qty(self, line_id, qty):
        with transaction(self.conn):
            line = self.conn.execute("SELECT * FROM order_lines WHERE id = ?", (line_id,)).fetchone()
            if line is None:
                return
            self._editable(line["order_id"])
            if qty <= 0:
                self.conn.execute("DELETE FROM order_lines WHERE id = ?", (line_id,))
            else:
                self.conn.execute("UPDATE order_lines SET qty = ?, kot_qty = MIN(kot_qty, ?) WHERE id = ?",
                                  (qty, qty, line_id))
            self._touch(line["order_id"])

    def set_line_note(self, line_id, note):
        with transaction(self.conn):
            line = self.conn.execute("SELECT order_id FROM order_lines WHERE id = ?", (line_id,)).fetchone()
            if line:
                self._editable(line["order_id"])
                self.conn.execute("UPDATE order_lines SET note = ? WHERE id = ?",
                                  ((note or "").strip() or None, line_id))

    def set_discount(self, order_id, kind, value):
        if kind not in (None, "pct", "amt"):
            raise StoreError("Unknown discount type.")
        if value and value < 0:
            raise StoreError("A discount cannot be negative.")
        if kind == "pct" and value > 10000:
            raise StoreError("A discount cannot be more than 100%.")
        with transaction(self.conn):
            self._editable(order_id)
            self.conn.execute("UPDATE orders SET discount_kind = ?, discount_value = ? WHERE id = ?",
                              (kind if value else None, value or 0, order_id))
            self._touch(order_id)

    def set_customer(self, order_id, name=None, phone=None, gstin=None, note=None):
        gstin = (gstin or "").strip().upper() or None
        if gstin and not gst.gstin_valid(gstin):
            raise StoreError("That GSTIN is not valid (check the 15 characters).")
        with transaction(self.conn):
            self._editable(order_id)
            self.conn.execute("UPDATE orders SET customer_name=?, customer_phone=?, customer_gstin=?, note=? "
                              "WHERE id=?", ((name or "").strip() or None, (phone or "").strip() or None,
                                             gstin, (note or "").strip() or None, order_id))

    def move_table(self, order_id, table_id):
        with transaction(self.conn):
            o = self._editable(order_id)
            if o["kind"] != "dine_in":
                raise StoreError("Only dine-in orders have a table.")
            busy = self.conn.execute("SELECT id FROM orders WHERE table_id = ? AND status IN ('open','billed') "
                                     "AND id != ?", (table_id, order_id)).fetchone()
            if busy:
                raise StoreError("That table already has a running order.")
            self.conn.execute("UPDATE orders SET table_id = ? WHERE id = ?", (table_id, order_id))

    def recalc(self, order_id):
        o = self.order(order_id)
        lines = self.order_lines(order_id)
        bill = gst.compute([gst.Line(l["qty"], l["price"], l["gst_rate"]) for l in lines],
                           inclusive=bool(o["prices_inclusive"]), discount_kind=o["discount_kind"],
                           discount_value=o["discount_value"], tax_free=o["kind"] == "aggregator")
        with transaction(self.conn):
            for l, t in zip(lines, bill.lines):
                self.conn.execute("UPDATE order_lines SET taxable=?, cgst=?, sgst=?, discount=? WHERE id=?",
                                  (t.taxable, t.cgst, t.sgst, t.discount, l["id"]))
            self.conn.execute("UPDATE orders SET subtotal=?, discount=?, taxable=?, cgst=?, sgst=?, round_off=?, "
                              "total=? WHERE id=?", (bill.subtotal, bill.discount, bill.taxable, bill.cgst,
                                                     bill.sgst, bill.round_off, bill.total, order_id))
        return bill

    def kot(self, order_id):
        """Lines not yet sent to the kitchen: [(name, qty, note)]; marks them sent."""
        with transaction(self.conn):
            self._editable(order_id)
            pending = [(l["name"], l["qty"] - l["kot_qty"], l["note"]) for l in self.order_lines(order_id)
                       if l["qty"] > l["kot_qty"]]
            self.conn.execute("UPDATE order_lines SET kot_qty = qty WHERE order_id = ?", (order_id,))
        return pending

    def bill(self, order_id):
        """Gives the order its bill number (once) and marks it billed."""
        with transaction(self.conn):
            o = self._editable(order_id)
            if not self.order_lines(order_id):
                raise StoreError("Add at least one item before billing.")
            self.recalc(order_id)
            if not o["bill_no"]:
                fy = gst.fy_label(dt.date.fromisoformat(o["business_date"]))
                seq = self.conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM orders WHERE fy = ?",
                                        (fy,)).fetchone()[0]
                self.conn.execute("UPDATE orders SET fy=?, seq=?, bill_no=? WHERE id=?",
                                  (fy, seq, "%s/%06d" % (fy, seq), order_id))
            self.conn.execute("UPDATE orders SET status = 'billed', billed_at = ? WHERE id = ?",
                              (self._stamp(), order_id))
        return self.order(order_id)

    def pay(self, order_id, parts):
        """parts: [(method, amount, reference)]. Cash may be more than due: the change is not kept.
        Returns the change to give back (paise)."""
        with transaction(self.conn):
            o = self.order(order_id)
            if o["status"] == "open" or not o["bill_no"]:
                o = self.bill(order_id)
            elif o["status"] != "billed":
                raise StoreError("This order is %s." % o["status"])
            if o["kind"] == "aggregator":
                parts = [("aggregator", o["total"], o["aggregator"])]
            parts = [(m, a, r) for m, a, r in parts if a]
            if any(m not in PAY_METHODS for m, _a, _r in parts):
                raise StoreError("Unknown payment method.")
            if any(a < 0 for _m, a, _r in parts):
                raise StoreError("Payments cannot be negative.")
            paid = sum(a for _m, a, _r in parts)
            due = o["total"]
            if paid < due:
                raise StoreError("Payment is short by %s." % _fmt(due - paid))
            change = paid - due
            cash = sum(a for m, a, _r in parts if m == "cash")
            if change > cash:
                raise StoreError("Only cash can be paid in excess (to give change).")
            stamp = self._stamp()
            left_change = change
            for method, amount, ref in parts:
                if method == "cash" and left_change:
                    keep = max(0, amount - left_change)
                    left_change -= amount - keep
                    amount = keep
                if amount:
                    self.conn.execute("INSERT INTO payments(order_id, method, amount, reference, at) "
                                      "VALUES (?,?,?,?,?)", (order_id, method, amount,
                                                             (ref or "").strip() or None, stamp))
            self.conn.execute("UPDATE orders SET status = 'paid', closed_at = ? WHERE id = ?", (stamp, order_id))
        return change

    def cancel(self, order_id, reason):
        reason = (reason or "").strip()
        if not reason:
            raise StoreError("Give a reason for cancelling.")
        with transaction(self.conn):
            o = self.order(order_id)
            if o["status"] == "cancelled":
                return
            self.conn.execute("DELETE FROM payments WHERE order_id = ?", (order_id,))
            self.conn.execute("UPDATE orders SET status='cancelled', cancel_reason=?, closed_at=? WHERE id=?",
                              (reason, self._stamp(), order_id))

    def delete_empty(self, order_id):
        """An order with no items and no bill number is simply removed."""
        with transaction(self.conn):
            o = self.order(order_id)
            if o["bill_no"] or self.order_lines(order_id):
                return False
            self.conn.execute("DELETE FROM orders WHERE id = ?", (order_id,))
            return True

    def running_orders(self):
        return self.conn.execute(
            "SELECT o.*, t.name AS table_name, (SELECT COUNT(*) FROM order_lines l WHERE l.order_id = o.id) AS n "
            "FROM orders o LEFT JOIN dining_tables t ON t.id = o.table_id "
            "WHERE o.status IN ('open','billed') ORDER BY o.opened_at").fetchall()

    def orders_between(self, start, end, status=None, search=None):
        sql = ("SELECT o.*, t.name AS table_name, "
               "(SELECT GROUP_CONCAT(DISTINCT method) FROM payments p WHERE p.order_id = o.id) AS methods "
               "FROM orders o LEFT JOIN dining_tables t ON t.id = o.table_id "
               "WHERE o.business_date BETWEEN ? AND ?")
        args = [start, end]
        if status:
            sql += " AND o.status = ?"
            args.append(status)
        if search:
            sql += " AND (o.bill_no LIKE ? OR o.customer_name LIKE ? OR o.customer_phone LIKE ?)"
            args += ["%" + search + "%"] * 3
        return self.conn.execute(sql + " ORDER BY o.opened_at DESC", args).fetchall()

    # ------------------------------------------------------------------ other income
    def add_income(self, date, method, amount, description=""):
        if amount <= 0:
            raise StoreError("Enter an amount above zero.")
        if method not in PAY_METHODS:
            raise StoreError("Unknown payment method.")
        with transaction(self.conn):
            return self.conn.execute("INSERT INTO other_income(date, method, amount, description, created_at) "
                                     "VALUES (?,?,?,?,?)", (date, method, amount, description.strip() or None,
                                                            self._stamp())).lastrowid

    def delete_income(self, income_id):
        with transaction(self.conn):
            self.conn.execute("DELETE FROM other_income WHERE id = ?", (income_id,))

    def income_between(self, start, end):
        return self.conn.execute("SELECT * FROM other_income WHERE date BETWEEN ? AND ? ORDER BY date, id",
                                 (start, end)).fetchall()

    # ------------------------------------------------------------------ expenses
    def expense_categories(self):
        return self.conn.execute("SELECT * FROM expense_categories ORDER BY sort, name").fetchall()

    def save_expense_category(self, name, cat_id=None):
        name = (name or "").strip()
        if not name:
            raise StoreError("Enter a category name.")
        try:
            with transaction(self.conn):
                if cat_id:
                    self.conn.execute("UPDATE expense_categories SET name = ? WHERE id = ?", (name, cat_id))
                    return cat_id
                sort = self.conn.execute("SELECT COALESCE(MAX(sort), 0) + 1 FROM expense_categories").fetchone()[0]
                return self.conn.execute("INSERT INTO expense_categories(name, sort) VALUES (?, ?)",
                                         (name, sort)).lastrowid
        except sqlite3.IntegrityError:
            raise StoreError("A category called %r already exists." % name) from None

    def suppliers(self):
        return self.conn.execute("SELECT * FROM suppliers ORDER BY name").fetchall()

    def supplier_id(self, name, gstin=None, phone=None):
        """Finds or creates a supplier by name (None for an empty name)."""
        name = (name or "").strip()
        if not name:
            return None
        gstin = (gstin or "").strip().upper() or None
        if gstin and not gst.gstin_valid(gstin):
            raise StoreError("The supplier's GSTIN is not valid.")
        with transaction(self.conn):
            row = self.conn.execute("SELECT id FROM suppliers WHERE name = ? COLLATE NOCASE", (name,)).fetchone()
            if row:
                if gstin or phone:
                    self.conn.execute("UPDATE suppliers SET gstin = COALESCE(?, gstin), phone = COALESCE(?, phone) "
                                      "WHERE id = ?", (gstin, (phone or "").strip() or None, row["id"]))
                return row["id"]
            return self.conn.execute("INSERT INTO suppliers(name, gstin, phone) VALUES (?,?,?)",
                                     (name, gstin, (phone or "").strip() or None)).lastrowid

    def save_expense(self, date, amount, category_id=None, supplier=None, description="", gst_amount=0,
                     invoice_no=None, method="cash", receipt_file=None, expense_id=None):
        """receipt_file: a path to copy into the receipts folder (photo or PDF of the bill)."""
        if amount is None or amount <= 0:
            raise StoreError("Enter the amount paid.")
        if gst_amount < 0 or gst_amount > amount:
            raise StoreError("The GST part must be between zero and the amount.")
        if method not in EXPENSE_METHODS:
            raise StoreError("Unknown payment method.")
        dt.date.fromisoformat(date)
        supplier_id = self.supplier_id(supplier) if isinstance(supplier, str) else supplier
        stored = None
        if receipt_file:
            from .paths import receipts_dir
            ext = os.path.splitext(receipt_file)[1].lower()[:6]
            stored = "%s-%s%s" % (date, os.urandom(4).hex(), ext)
            shutil.copy2(receipt_file, os.path.join(receipts_dir(), stored))
        row = (date, category_id, supplier_id, (description or "").strip() or None, amount, gst_amount,
               (invoice_no or "").strip() or None, method)
        with transaction(self.conn):
            if expense_id:
                self.conn.execute("UPDATE expenses SET date=?, category_id=?, supplier_id=?, description=?, amount=?, "
                                  "gst=?, invoice_no=?, method=? WHERE id=?", row + (expense_id,))
                if stored:
                    self.conn.execute("UPDATE expenses SET receipt = ? WHERE id = ?", (stored, expense_id))
                return expense_id
            return self.conn.execute(
                "INSERT INTO expenses(date, category_id, supplier_id, description, amount, gst, invoice_no, method, "
                "receipt, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)", row + (stored, self._stamp())).lastrowid

    def delete_expense(self, expense_id):
        with transaction(self.conn):
            self.conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))

    def expenses_between(self, start, end, category_id=None, search=None):
        sql = ("SELECT e.*, c.name AS category, s.name AS supplier, s.gstin AS supplier_gstin FROM expenses e "
               "LEFT JOIN expense_categories c ON c.id = e.category_id "
               "LEFT JOIN suppliers s ON s.id = e.supplier_id WHERE e.date BETWEEN ? AND ?")
        args = [start, end]
        if category_id:
            sql += " AND e.category_id = ?"
            args.append(category_id)
        if search:
            sql += " AND (e.description LIKE ? OR s.name LIKE ? OR e.invoice_no LIKE ?)"
            args += ["%" + search + "%"] * 3
        return self.conn.execute(sql + " ORDER BY e.date DESC, e.id DESC", args).fetchall()

    # ------------------------------------------------------------------ the day
    def day_summary(self, date):
        """Takings and cash position for one trading day."""
        q = self.conn.execute
        by_method = {r["method"]: r["s"] for r in q(
            "SELECT p.method, SUM(p.amount) AS s FROM payments p JOIN orders o ON o.id = p.order_id "
            "WHERE o.business_date = ? AND o.status = 'paid' GROUP BY p.method", (date,))}
        income = {r["method"]: r["s"] for r in q(
            "SELECT method, SUM(amount) AS s FROM other_income WHERE date = ? GROUP BY method", (date,))}
        exp = {r["method"]: r["s"] for r in q(
            "SELECT method, SUM(amount) AS s FROM expenses WHERE date = ? GROUP BY method", (date,))}
        o = q("SELECT COUNT(*) AS n, COALESCE(SUM(total), 0) AS total, COALESCE(SUM(taxable), 0) AS taxable, "
              "COALESCE(SUM(cgst + sgst), 0) AS tax, COALESCE(SUM(discount), 0) AS discount "
              "FROM orders WHERE business_date = ? AND status = 'paid'", (date,)).fetchone()
        cancelled = q("SELECT COUNT(*) FROM orders WHERE business_date = ? AND status = 'cancelled'",
                      (date,)).fetchone()[0]
        running = q("SELECT COUNT(*) FROM orders WHERE business_date = ? AND status IN ('open','billed')",
                    (date,)).fetchone()[0]
        closing = q("SELECT * FROM day_closings WHERE date = ?", (date,)).fetchone()
        prev = q("SELECT counted_cash FROM day_closings WHERE date < ? ORDER BY date DESC LIMIT 1",
                 (date,)).fetchone()
        opening = closing["opening_cash"] if closing else (prev["counted_cash"] if prev
                                                           else self.setting_int("opening_cash", 0))
        cash_in = by_method.get("cash", 0) + income.get("cash", 0)
        cash_out = exp.get("cash", 0)
        return {
            "date": date, "bills": o["n"], "sales_total": o["total"], "taxable": o["taxable"],
            "tax": o["tax"], "discount": o["discount"], "cancelled": cancelled, "running": running,
            "by_method": by_method, "income": income, "expenses": exp,
            "total_income": sum(income.values()), "total_expenses": sum(exp.values()),
            "opening_cash": opening, "cash_in": cash_in, "cash_out": cash_out,
            "expected_cash": opening + cash_in - cash_out, "closing": closing,
        }

    def close_day(self, date, counted_cash, note=""):
        s = self.day_summary(date)
        if s["running"]:
            raise StoreError("%d order(s) of this day are still running: settle or cancel them first."
                             % s["running"])
        with transaction(self.conn):
            self.conn.execute(
                "INSERT INTO day_closings(date, opening_cash, cash_sales, cash_expenses, expected_cash, counted_cash, "
                "difference, note, closed_at) VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(date) DO UPDATE SET "
                "opening_cash=excluded.opening_cash, cash_sales=excluded.cash_sales, "
                "cash_expenses=excluded.cash_expenses, expected_cash=excluded.expected_cash, "
                "counted_cash=excluded.counted_cash, difference=excluded.difference, note=excluded.note, "
                "closed_at=excluded.closed_at",
                (date, s["opening_cash"], s["cash_in"], s["cash_out"], s["expected_cash"], counted_cash,
                 counted_cash - s["expected_cash"], (note or "").strip() or None, self._stamp()))
        return counted_cash - s["expected_cash"]


def _fmt(p):
    from .money import fmt
    return fmt(p)
