"""Exports for the accountant: Excel workbook of a report period, or CSV files.

Amounts are written as numbers in rupees (two decimals) so they add up in Excel.
"""
import csv

from .money import pct
from .store import EXPENSE_METHODS, ORDER_KINDS, PAY_METHODS


def _r(paise):
    return round(paise / 100, 2)


def report_sheets(store, report):
    """[(sheet title, header, rows)] for a report period."""
    r = report
    summary = [
        ("Period", "%s to %s" % (r.start, r.end)),
        ("Bills", r.bills), ("Gross sales (as entered)", _r(r.gross)), ("Discounts", _r(r.discount)),
        ("Net sales (excl. GST)", _r(r.net_sales)), ("CGST collected", _r(r.cgst)), ("SGST collected", _r(r.sgst)),
        ("Round off", _r(r.round_off)), ("Collected from customers", _r(r.collected)),
        ("Other income", _r(r.other_income)), ("Expenses paid (incl. GST)", _r(r.expenses_total)),
        ("GST on expenses", _r(r.expenses_gst)),
        ("Expenses counted as cost", _r(r.expense_cost)),
        ("Profit (net sales + other income - cost)", _r(r.profit)),
        ("Cancelled bills", r.cancelled), ("Cancelled value", _r(r.cancelled_value)),
    ]
    sheets = [("Summary", ["Item", "Value"], summary)]
    sheets.append(("GST", ["GST rate", "Taxable value", "CGST", "SGST", "Total tax"],
                   [(pct(rate), _r(t), _r(c), _r(s), _r(c + s)) for rate, t, c, s in r.gst_by_rate] +
                   [("Aggregator - %s (sec. 9(5))" % name, _r(v), 0, 0, 0)
                    for name, (_n, v) in r.aggregator_sales.items()]))
    sheets.append(("Daily", ["Date", "Sales", "Expenses", "Net"],
                   [(d, _r(s), _r(e), _r(s - e)) for d, s, e in r.by_day]))
    sheets.append(("Expenses by category", ["Category", "Amount", "GST included"],
                   [(n, _r(a), _r(g)) for n, a, g in r.expenses_by_category]))
    sheets.append(("Top items", ["Item", "Qty", "Sales"], [(n, q, _r(v)) for n, q, v in r.top_items]))
    bills = []
    for o in store.orders_between(r.start, r.end):
        if o["status"] not in ("paid", "cancelled") or not o["bill_no"]:
            continue
        bills.append((o["bill_no"], o["business_date"], ORDER_KINDS.get(o["kind"], o["kind"]),
                      o["aggregator"] or "", o["customer_name"] or "", o["customer_gstin"] or "",
                      _r(o["taxable"]), _r(o["cgst"]), _r(o["sgst"]), _r(o["round_off"]), _r(o["total"]),
                      ", ".join(PAY_METHODS.get(m, m) for m in (o["methods"] or "").split(",") if m),
                      o["status"], o["cancel_reason"] or ""))
    sheets.append(("Bills", ["Bill no", "Date", "Type", "Aggregator", "Customer", "Customer GSTIN", "Taxable",
                             "CGST", "SGST", "Round off", "Total", "Paid by", "Status", "Cancel reason"],
                   sorted(bills)))
    sheets.append(("Expenses", ["Date", "Category", "Supplier", "Supplier GSTIN", "Invoice no", "Description",
                                "Amount", "GST", "Paid by"],
                   [(e["date"], e["category"] or "", e["supplier"] or "", e["supplier_gstin"] or "",
                     e["invoice_no"] or "", e["description"] or "", _r(e["amount"]), _r(e["gst"]),
                     EXPENSE_METHODS.get(e["method"], e["method"]))
                    for e in reversed(store.expenses_between(r.start, r.end))]))
    return sheets


def to_xlsx(store, report, path):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    wb.remove(wb.active)
    head_font, head_fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="B5482B")
    for title, header, rows in report_sheets(store, report):
        ws = wb.create_sheet(title[:31])
        ws.append(header)
        for cell in ws[1]:
            cell.font, cell.fill = head_font, head_fill
        for row in rows:
            ws.append(list(row))
        for i, col in enumerate(header, start=1):
            width = max([len(str(col))] + [len(str(r[i - 1])) for r in rows[:500]]) + 2
            ws.column_dimensions[get_column_letter(i)].width = min(48, width)
            for cell in ws[get_column_letter(i)][1:]:
                if isinstance(cell.value, float):
                    cell.number_format = "#,##0.00"
        ws.freeze_panes = "A2"
    wb.save(path)


def to_csv(rows, header, path):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:   # BOM: Excel opens UTF-8 correctly
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
