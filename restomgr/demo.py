"""Sample data: a South Indian cafe menu, ten tables and a month of orders and expenses.

Used by `python -m restomgr --demo` (separate data folder) and for screenshots.
"""
import datetime as dt
import random

from .store import Store

MENU = {
    "Breakfast": [("Idli (2 pcs)", 6000, True), ("Medu Vada (2 pcs)", 7000, True), ("Masala Dosa", 11000, True),
                  ("Ghee Roast Dosa", 14000, True), ("Rava Upma", 8000, True), ("Pongal", 9000, True)],
    "Meals": [("South Indian Thali", 22000, True), ("Curd Rice", 9000, True), ("Chicken Biryani", 26000, False),
              ("Veg Biryani", 19000, True), ("Fish Curry Meals", 28000, False)],
    "Snacks": [("Samosa (2 pcs)", 5000, True), ("Paneer 65", 18000, True), ("Chicken 65", 22000, False)],
    "Drinks": [("Filter Coffee", 4000, True), ("Masala Chai", 3000, True), ("Sweet Lassi", 7000, True),
               ("Fresh Lime Soda", 6000, True)],
    "Desserts": [("Gulab Jamun (2 pcs)", 6000, True), ("Payasam", 7000, True)],
}
PACKAGED = [("Mineral Water 1L", 2000, 1800)]          # packaged goods: 18% GST at MRP


def populate(store, days=30, seed=7, today=None):
    rnd = random.Random(seed)
    today = today or dt.date.today()
    store.set_settings({"restaurant_name": "Annapoorna Tiffin Room", "address": "12, 4th Cross, Jayanagar\n"
                        "Bengaluru 560011", "phone": "080 0000 0000", "gstin": "29AAPFU0939F1ZR",
                        "state": "Karnataka", "fssai": "11200000000000", "opening_cash": "500000"})
    ids = []
    for cat, items in MENU.items():
        cid = store.save_category(cat)
        for name, price, veg in items:
            ids.append(store.save_item(name, price, 500, cid, veg=veg))
    drinks = store.conn.execute("SELECT id FROM categories WHERE name = 'Drinks'").fetchone()[0]
    for name, price, rate in PACKAGED:
        ids.append(store.save_item(name, price, rate, drinks))
    tables = [store.save_table("T%d" % i, 4 if i % 3 else 6) for i in range(1, 11)]
    cats = {c["name"]: c["id"] for c in store.expense_categories()}
    real_clock = store.clock
    try:
        for back in range(days, -1, -1):
            day = today - dt.timedelta(days=back)
            n = rnd.randint(34, 50) + (16 if day.weekday() >= 5 else 0)
            for _ in range(n if back else 9):
                store.clock = lambda d=day: dt.datetime.combine(d, dt.time(rnd.randint(7, 21), rnd.randint(0, 59)))
                r = rnd.random()
                if r < 0.55:
                    oid = store.open_order("dine_in", table_id=rnd.choice(tables))
                elif r < 0.8:
                    oid = store.open_order("takeaway")
                else:
                    oid = store.open_order("aggregator", aggregator=rnd.choice(["Swiggy", "Zomato"]))
                for _i in range(rnd.randint(1, 4)):
                    store.add_item(oid, rnd.choice(ids), rnd.choice([1, 1, 1, 2]))
                if back == 0 and rnd.random() < 0.5:
                    continue                                      # leave some orders running today
                if rnd.random() < 0.03:
                    store.bill(oid)
                    store.cancel(oid, "Customer left")
                    continue
                if rnd.random() < 0.08:
                    store.set_discount(oid, "pct", 1000)
                total = store.bill(oid)["total"]
                method = rnd.choices(["cash", "upi", "card"], [4, 5, 1])[0]
                store.pay(oid, [(method, total, None)])
            store.clock = lambda d=day: dt.datetime.combine(d, dt.time(10, 0))
            store.save_expense(day.isoformat(), rnd.randint(1200, 2200) * 100, cats["Vegetables & fruits"],
                               supplier="KR Market Traders", method="cash")
            store.save_expense(day.isoformat(), rnd.randint(500, 900) * 100, cats["Dairy"], supplier="Nandini Milk",
                               method="upi")
            if day.day == 1 or back == days:
                store.save_expense(day.isoformat(), 3500000, cats["Rent"], supplier="Landlord", method="bank",
                                   description="Monthly rent")
                store.save_expense(day.isoformat(), 9600000, cats["Salaries & wages"], method="bank",
                                   description="Staff salaries")
            if day.weekday() == 0:
                store.save_expense(day.isoformat(), 354000, cats["Gas & fuel"], supplier="Indane Gas",
                                   gst_amount=17000, invoice_no="IG-%s" % day.strftime("%m%d"), method="upi")
                store.save_expense(day.isoformat(), 236000, cats["Packaging"], supplier="EcoPack",
                                   gst_amount=36000, method="upi")
            if back:
                s = store.day_summary(day.isoformat())
                store.close_day(day.isoformat(), s["expected_cash"] - rnd.choice([0, 0, 0, 1000, 5000]))
    finally:
        store.clock = real_clock


def ensure(path):
    """Opens the demo database, filling it on first use."""
    s = Store(path)
    if not s.menu_items():
        populate(s)
    return s
