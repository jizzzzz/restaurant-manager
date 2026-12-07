"""SQLite storage: schema, migrations and the connection.

Money columns are INTEGER paise, rates INTEGER basis points, dates ISO text (YYYY-MM-DD) and
timestamps ISO text in local time (YYYY-MM-DDTHH:MM:SS).
"""
import sqlite3

SCHEMA_VERSION = 1

SCHEMA = [
    # version 1
    """
    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);

    CREATE TABLE categories (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, sort INTEGER NOT NULL DEFAULT 0);

    CREATE TABLE menu_items (
        id INTEGER PRIMARY KEY,
        category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
        name TEXT NOT NULL,
        code TEXT,
        price INTEGER NOT NULL CHECK (price >= 0),
        gst_rate INTEGER NOT NULL DEFAULT 500,
        veg INTEGER NOT NULL DEFAULT 1,
        active INTEGER NOT NULL DEFAULT 1,
        sort INTEGER NOT NULL DEFAULT 0);

    CREATE TABLE dining_tables (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, seats INTEGER NOT NULL DEFAULT 4,
        active INTEGER NOT NULL DEFAULT 1, sort INTEGER NOT NULL DEFAULT 0);

    CREATE TABLE orders (
        id INTEGER PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('dine_in','takeaway','delivery','aggregator')),
        table_id INTEGER REFERENCES dining_tables(id),
        aggregator TEXT,                       -- Swiggy, Zomato... when kind = 'aggregator'
        status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','billed','paid','cancelled')),
        opened_at TEXT NOT NULL,
        billed_at TEXT,
        closed_at TEXT,
        business_date TEXT NOT NULL,           -- the trading day the sale belongs to
        fy TEXT, seq INTEGER, bill_no TEXT UNIQUE,
        customer_name TEXT, customer_phone TEXT, customer_gstin TEXT,
        prices_inclusive INTEGER NOT NULL DEFAULT 1,
        discount_kind TEXT, discount_value INTEGER NOT NULL DEFAULT 0,
        subtotal INTEGER NOT NULL DEFAULT 0, discount INTEGER NOT NULL DEFAULT 0,
        taxable INTEGER NOT NULL DEFAULT 0, cgst INTEGER NOT NULL DEFAULT 0,
        sgst INTEGER NOT NULL DEFAULT 0, round_off INTEGER NOT NULL DEFAULT 0,
        total INTEGER NOT NULL DEFAULT 0,
        note TEXT, cancel_reason TEXT,
        UNIQUE (fy, seq));
    CREATE INDEX orders_date ON orders(business_date, status);

    CREATE TABLE order_lines (
        id INTEGER PRIMARY KEY,
        order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
        item_id INTEGER REFERENCES menu_items(id) ON DELETE SET NULL,
        name TEXT NOT NULL,
        qty INTEGER NOT NULL CHECK (qty > 0),
        price INTEGER NOT NULL,
        gst_rate INTEGER NOT NULL,
        note TEXT,
        kot_qty INTEGER NOT NULL DEFAULT 0,    -- quantity already sent to the kitchen
        taxable INTEGER NOT NULL DEFAULT 0, cgst INTEGER NOT NULL DEFAULT 0,
        sgst INTEGER NOT NULL DEFAULT 0, discount INTEGER NOT NULL DEFAULT 0);
    CREATE INDEX order_lines_order ON order_lines(order_id);

    CREATE TABLE payments (
        id INTEGER PRIMARY KEY,
        order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
        method TEXT NOT NULL,                  -- cash, upi, card, aggregator, other
        amount INTEGER NOT NULL,
        reference TEXT,
        at TEXT NOT NULL);
    CREATE INDEX payments_order ON payments(order_id);

    CREATE TABLE other_income (               -- sales recorded outside the POS
        id INTEGER PRIMARY KEY, date TEXT NOT NULL, method TEXT NOT NULL,
        amount INTEGER NOT NULL, description TEXT, created_at TEXT NOT NULL);
    CREATE INDEX other_income_date ON other_income(date);

    CREATE TABLE day_closings (
        date TEXT PRIMARY KEY,
        opening_cash INTEGER NOT NULL DEFAULT 0,
        cash_sales INTEGER NOT NULL DEFAULT 0,
        cash_expenses INTEGER NOT NULL DEFAULT 0,
        expected_cash INTEGER NOT NULL DEFAULT 0,
        counted_cash INTEGER NOT NULL DEFAULT 0,
        difference INTEGER NOT NULL DEFAULT 0,
        note TEXT, closed_at TEXT NOT NULL);

    CREATE TABLE expense_categories (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, sort INTEGER NOT NULL DEFAULT 0);

    CREATE TABLE suppliers (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, gstin TEXT, phone TEXT, note TEXT);

    CREATE TABLE expenses (
        id INTEGER PRIMARY KEY,
        date TEXT NOT NULL,
        category_id INTEGER REFERENCES expense_categories(id) ON DELETE SET NULL,
        supplier_id INTEGER REFERENCES suppliers(id) ON DELETE SET NULL,
        description TEXT,
        amount INTEGER NOT NULL CHECK (amount >= 0),   -- total paid, including GST
        gst INTEGER NOT NULL DEFAULT 0,                -- GST included in amount (from the invoice)
        invoice_no TEXT,
        method TEXT NOT NULL DEFAULT 'cash',
        receipt TEXT,                                  -- file name inside receipts/
        created_at TEXT NOT NULL);
    CREATE INDEX expenses_date ON expenses(date);
    """,
]

DEFAULT_SETTINGS = {
    "restaurant_name": "My Restaurant",
    "address": "",
    "phone": "",
    "gstin": "",
    "fssai": "",
    "state": "",
    "prices_inclusive": "1",
    "default_gst_rate": "500",
    "itc_eligible": "0",          # 1 for the 18% scheme with input tax credit
    "bill_footer": "Thank you! Visit again.",
    "aggregators": "Swiggy,Zomato",
    "day_start_hour": "4",        # sales before 4 am count for the previous day
    "opening_cash": "0",
    "paper_width_mm": "80",
    "backup_keep": "30",
    "manager_pin": "",            # salted hash; empty = no PIN
}

DEFAULT_EXPENSE_CATEGORIES = [
    "Vegetables & fruits", "Meat & fish", "Dairy", "Groceries & dry goods", "Gas & fuel",
    "Rent", "Electricity & water", "Salaries & wages", "Packaging", "Cleaning & supplies",
    "Repairs & maintenance", "Aggregator commission", "Marketing", "Licences & fees", "Other",
]


def connect(path):
    conn = sqlite3.connect(path, isolation_level=None, detect_types=0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    migrate(conn)
    return conn


def migrate(conn):
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > SCHEMA_VERSION:
        raise RuntimeError("this database was made by a newer version of the app (schema %d)" % version)
    for v in range(version, SCHEMA_VERSION):
        with transaction(conn):
            for stmt in _split(SCHEMA[v]):
                conn.execute(stmt)
            conn.execute("PRAGMA user_version = %d" % (v + 1))
    if version == 0:
        with transaction(conn):
            conn.executemany("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)",
                             DEFAULT_SETTINGS.items())
            conn.executemany("INSERT OR IGNORE INTO expense_categories(name, sort) VALUES (?, ?)",
                             [(n, i) for i, n in enumerate(DEFAULT_EXPENSE_CATEGORIES)])
    else:
        conn.executemany("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)",
                         DEFAULT_SETTINGS.items())


def _split(script):
    return [s.strip() for s in script.split(";") if s.strip()]


class transaction:
    """with transaction(conn): ... -> BEGIN IMMEDIATE / COMMIT, ROLLBACK on error. Nestable."""

    def __init__(self, conn):
        self.conn = conn
        self.outer = False

    def __enter__(self):
        if not self.conn.in_transaction:
            self.conn.execute("BEGIN IMMEDIATE")
            self.outer = True
        return self.conn

    def __exit__(self, exc_type, exc, tb):
        if self.outer:
            self.conn.execute("ROLLBACK" if exc_type else "COMMIT")
        return False
