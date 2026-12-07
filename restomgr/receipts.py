"""Printable bill (tax invoice) and kitchen order ticket, as simple HTML for Qt's text renderer.

Kept narrow and monochrome for 58/80 mm thermal printers; prints fine on A4 too.
"""
import datetime as dt
from html import escape

from .gst import RESTAURANT_SAC
from .money import fmt, pct

KIND_LABEL = {"dine_in": "Dine-in", "takeaway": "Takeaway", "delivery": "Delivery", "aggregator": "Online"}

_STYLE = """
<style>
 body { font-family: 'DejaVu Sans Mono', 'Consolas', monospace; font-size: 9pt; }
 h1 { font-size: 12pt; margin: 0; text-align: center; }
 .c { text-align: center; } .r { text-align: right; } .b { font-weight: bold; }
 table { width: 100%; border-collapse: collapse; }
 td { padding: 1px 0 1px 6px; vertical-align: top; }
 .sep td { border-top: 1px dashed #000; }
 .big { font-size: 11pt; font-weight: bold; }
</style>
"""


def half_rate(bp):
    """The CGST/SGST share of a GST rate: 500 -> '2.5%', 1800 -> '9%', 25 -> '0.125%'."""
    whole, frac = divmod(bp * 5, 1000)        # bp/2 in percent = bp*5/1000
    return ("%d.%03d" % (whole, frac)).rstrip("0").rstrip(".") + "%"


def _when(stamp):
    try:
        return dt.datetime.fromisoformat(stamp).strftime("%d-%m-%Y %H:%M")
    except (TypeError, ValueError):
        return stamp or ""


def bill_html(order, lines, payments, settings):
    s = settings
    out = [_STYLE, "<h1>%s</h1>" % escape(s.get("restaurant_name", ""))]
    for key in ("address", "phone"):
        if s.get(key):
            out.append("<div class='c'>%s</div>" % escape(s[key]).replace("\n", "<br>"))
    if s.get("gstin"):
        out.append("<div class='c'>GSTIN: %s</div>" % escape(s["gstin"]))
    if s.get("fssai"):
        out.append("<div class='c'>FSSAI Lic. No: %s</div>" % escape(s["fssai"]))
    tax_free = order["kind"] == "aggregator"
    title = "BILL OF SUPPLY" if tax_free or not s.get("gstin") else "TAX INVOICE"
    out.append("<p class='c b'>%s</p>" % title)
    meta = [("Bill No", order["bill_no"] or "(not billed)"), ("Date", _when(order["billed_at"] or order["opened_at"])),
            ("Type", KIND_LABEL.get(order["kind"], order["kind"]) +
             (" - Table %s" % order["table_name"] if order["table_name"] else "") +
             (" - %s" % order["aggregator"] if order["aggregator"] else ""))]
    if order["customer_name"]:
        meta.append(("Customer", order["customer_name"]))
    if order["customer_phone"]:
        meta.append(("Phone", order["customer_phone"]))
    if order["customer_gstin"]:
        meta.append(("Cust. GSTIN", order["customer_gstin"]))
    out.append("<table width='100%' cellspacing='0' cellpadding='1'>" + "".join("<tr><td>%s</td><td class='r'>%s</td></tr>" % (escape(k), escape(str(v)))
                                   for k, v in meta) + "</table>")
    out.append("<table width='100%' cellspacing='0' cellpadding='1'><tr class='sep'><td class='b'>Item</td><td class='r b'>Qty</td>"
               "<td class='r b'>Rate</td><td class='r b'>Amount</td></tr>")
    for l in lines:
        out.append("<tr><td>%s</td><td class='r'>%d</td><td class='r'>%s</td><td class='r'>%s</td></tr>"
                   % (escape(l["name"]), l["qty"], fmt(l["price"], symbol=False), fmt(l["qty"] * l["price"], symbol=False)))
        if l["note"]:
            out.append("<tr><td colspan='4'>&nbsp;&nbsp;<i>%s</i></td></tr>" % escape(l["note"]))
    rows = [("Subtotal", order["subtotal"])]
    if order["discount"]:
        rows.append(("Discount", -order["discount"]))
    if not tax_free:
        rows.append(("Taxable value", order["taxable"]))
        rates = sorted({l["gst_rate"] for l in lines})
        if len(rates) == 1 and rates[0]:
            rows.append(("CGST @ %s" % half_rate(rates[0]), order["cgst"]))
            rows.append(("SGST @ %s" % half_rate(rates[0]), order["sgst"]))
        elif order["cgst"] or order["sgst"]:
            rows.append(("CGST", order["cgst"]))
            rows.append(("SGST", order["sgst"]))
    if order["round_off"]:
        rows.append(("Round off", order["round_off"]))
    out.append("<tr class='sep'><td colspan='4'></td></tr>")
    for label, value in rows:
        out.append("<tr><td colspan='3'>%s</td><td class='r'>%s</td></tr>" % (escape(label), fmt(value, symbol=False)))
    out.append("<tr class='sep'><td colspan='3' class='big'>TOTAL</td><td class='r big'>%s</td></tr></table>"
               % fmt(order["total"]))
    if tax_free:
        out.append("<p class='c'>GST on this supply is paid by the e-commerce operator under section 9(5) "
                   "of the CGST Act.</p>")
    elif s.get("gstin"):
        out.append("<p class='c'>SAC %s &middot; Prices %s GST</p>"
                   % (RESTAURANT_SAC, "include" if order["prices_inclusive"] else "exclude"))
    if payments:
        labels = {"cash": "Cash", "upi": "UPI", "card": "Card", "aggregator": "Aggregator", "other": "Other"}
        out.append("<table width='100%' cellspacing='0' cellpadding='1'>" + "".join("<tr><td>Paid by %s</td><td class='r'>%s</td></tr>"
                                       % (labels.get(p["method"], p["method"]), fmt(p["amount"]))
                                       for p in payments) + "</table>")
    if order["status"] == "cancelled":
        out.append("<p class='c big'>*** CANCELLED ***</p>")
    if s.get("bill_footer"):
        out.append("<p class='c'>%s</p>" % escape(s["bill_footer"]))
    return "".join(out)


def kot_html(order, items, settings):
    """items: [(name, qty, note)] as returned by Store.kot()."""
    head = KIND_LABEL.get(order["kind"], order["kind"])
    if order["table_name"]:
        head += " - TABLE %s" % order["table_name"]
    if order["aggregator"]:
        head += " - %s" % order["aggregator"]
    out = [_STYLE, "<h1>KOT</h1>", "<p class='c big'>%s</p>" % escape(head),
           "<div class='c'>Order #%d &middot; %s</div>" % (order["id"], dt.datetime.now().strftime("%d-%m %H:%M")),
           "<table width='100%' cellspacing='0' cellpadding='1'><tr class='sep'><td class='b'>Item</td><td class='r b'>Qty</td></tr>"]
    for name, qty, note in items:
        out.append("<tr><td class='big'>%s</td><td class='r big'>%d</td></tr>" % (escape(name), qty))
        if note:
            out.append("<tr><td colspan='2'>&nbsp;&nbsp;&raquo; %s</td></tr>" % escape(note))
    out.append("<tr class='sep'><td colspan='2'></td></tr></table>")
    return "".join(out)
