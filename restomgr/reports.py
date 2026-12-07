"""Reports for a date range: sales, GST, expenses, profit and loss.

Profit uses net sales (without GST, which belongs to the government). Expenses count in full,
GST included, unless the restaurant can claim input tax credit (the 18% scheme): then the GST
on purchases is recoverable and left out of the cost.
"""
import datetime as dt
from dataclasses import dataclass, field


@dataclass
class Report:
    start: str
    end: str
    bills: int = 0
    gross: int = 0               # sum of line values as entered
    discount: int = 0
    net_sales: int = 0           # taxable value (excl. GST)
    cgst: int = 0
    sgst: int = 0
    round_off: int = 0
    collected: int = 0           # what customers paid (bill totals)
    cancelled: int = 0
    cancelled_value: int = 0
    other_income: int = 0
    expenses_total: int = 0      # amount paid incl. GST
    expenses_gst: int = 0
    expense_cost: int = 0        # what counts as cost in the profit
    profit: int = 0
    itc_eligible: bool = False
    by_kind: dict = field(default_factory=dict)        # kind -> [bills, total]
    by_method: dict = field(default_factory=dict)      # method -> amount
    by_day: list = field(default_factory=list)         # [(date, sales total, expenses)]
    gst_by_rate: list = field(default_factory=list)    # [(rate, taxable, cgst, sgst)]
    aggregator_sales: dict = field(default_factory=dict)  # name -> [bills, value] (GST by operator)
    expenses_by_category: list = field(default_factory=list)  # [(name, amount, gst)]
    top_items: list = field(default_factory=list)      # [(name, qty, value)]
    avg_bill: int = 0

    @property
    def gst(self):
        return self.cgst + self.sgst


def build(store, start, end, top=15):
    q = store.conn.execute
    r = Report(start=start, end=end, itc_eligible=store.setting("itc_eligible") == "1")
    row = q("SELECT COUNT(*) n, COALESCE(SUM(subtotal),0) g, COALESCE(SUM(discount),0) d, "
            "COALESCE(SUM(taxable),0) t, COALESCE(SUM(cgst),0) c, COALESCE(SUM(sgst),0) s, "
            "COALESCE(SUM(round_off),0) ro, COALESCE(SUM(total),0) tot FROM orders "
            "WHERE status = 'paid' AND business_date BETWEEN ? AND ?", (start, end)).fetchone()
    r.bills, r.gross, r.discount, r.net_sales = row["n"], row["g"], row["d"], row["t"]
    r.cgst, r.sgst, r.round_off, r.collected = row["c"], row["s"], row["ro"], row["tot"]
    r.avg_bill = r.collected // r.bills if r.bills else 0
    row = q("SELECT COUNT(*) n, COALESCE(SUM(total),0) v FROM orders WHERE status = 'cancelled' "
            "AND bill_no IS NOT NULL AND business_date BETWEEN ? AND ?", (start, end)).fetchone()
    r.cancelled, r.cancelled_value = row["n"], row["v"]
    for x in q("SELECT kind, COUNT(*) n, SUM(total) v FROM orders WHERE status = 'paid' "
               "AND business_date BETWEEN ? AND ? GROUP BY kind", (start, end)):
        r.by_kind[x["kind"]] = [x["n"], x["v"]]
    for x in q("SELECT p.method, SUM(p.amount) v FROM payments p JOIN orders o ON o.id = p.order_id "
               "WHERE o.status = 'paid' AND o.business_date BETWEEN ? AND ? GROUP BY p.method", (start, end)):
        r.by_method[x["method"]] = x["v"]
    for x in q("SELECT l.gst_rate rate, SUM(l.taxable) t, SUM(l.cgst) c, SUM(l.sgst) s FROM order_lines l "
               "JOIN orders o ON o.id = l.order_id WHERE o.status = 'paid' AND o.kind != 'aggregator' "
               "AND o.business_date BETWEEN ? AND ? GROUP BY l.gst_rate ORDER BY l.gst_rate", (start, end)):
        r.gst_by_rate.append((x["rate"], x["t"], x["c"], x["s"]))
    for x in q("SELECT aggregator, COUNT(*) n, SUM(taxable) v FROM orders WHERE status = 'paid' "
               "AND kind = 'aggregator' AND business_date BETWEEN ? AND ? GROUP BY aggregator", (start, end)):
        r.aggregator_sales[x["aggregator"] or "?"] = [x["n"], x["v"]]
    for x in q("SELECT l.name, SUM(l.qty) qty, SUM(l.taxable + l.cgst + l.sgst) v FROM order_lines l "
               "JOIN orders o ON o.id = l.order_id WHERE o.status = 'paid' AND o.business_date BETWEEN ? AND ? "
               "GROUP BY l.name ORDER BY qty DESC, v DESC LIMIT ?", (start, end, top)):
        r.top_items.append((x["name"], x["qty"], x["v"]))
    r.other_income = q("SELECT COALESCE(SUM(amount),0) FROM other_income WHERE date BETWEEN ? AND ?",
                       (start, end)).fetchone()[0]
    for x in q("SELECT COALESCE(c.name, 'Uncategorised') name, SUM(e.amount) a, SUM(e.gst) g FROM expenses e "
               "LEFT JOIN expense_categories c ON c.id = e.category_id WHERE e.date BETWEEN ? AND ? "
               "GROUP BY name ORDER BY a DESC", (start, end)):
        r.expenses_by_category.append((x["name"], x["a"], x["g"]))
        r.expenses_total += x["a"]
        r.expenses_gst += x["g"]
    r.expense_cost = r.expenses_total - (r.expenses_gst if r.itc_eligible else 0)
    r.profit = r.net_sales + r.other_income - r.expense_cost

    sales = {x["d"]: x["v"] for x in q(
        "SELECT business_date d, SUM(total) v FROM orders WHERE status = 'paid' AND business_date BETWEEN ? AND ? "
        "GROUP BY business_date", (start, end))}
    for x in q("SELECT date d, SUM(amount) v FROM other_income WHERE date BETWEEN ? AND ? GROUP BY date",
               (start, end)):
        sales[x["d"]] = sales.get(x["d"], 0) + x["v"]
    exp = {x["d"]: x["v"] for x in q(
        "SELECT date d, SUM(amount) v FROM expenses WHERE date BETWEEN ? AND ? GROUP BY date", (start, end))}
    d, last = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    while d <= last and (last - dt.date.fromisoformat(start)).days <= 366:
        key = d.isoformat()
        r.by_day.append((key, sales.get(key, 0), exp.get(key, 0)))
        d += dt.timedelta(days=1)
    return r


def month_range(day):
    first = day.replace(day=1)
    nxt = (first + dt.timedelta(days=32)).replace(day=1)
    return first.isoformat(), (nxt - dt.timedelta(days=1)).isoformat()


def fy_range(day):
    start = dt.date(day.year if day.month >= 4 else day.year - 1, 4, 1)
    return start.isoformat(), dt.date(start.year + 1, 3, 31).isoformat()
