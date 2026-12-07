"""Makes docs/demo.gif and docs/social-preview.png by driving the real app offscreen with demo data.

    QT_QPA_PLATFORM=offscreen python docs/make_demo.py        (needs Pillow)
"""
import datetime as dt
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["RESTOMGR_HOME"] = tempfile.mkdtemp(prefix="restomgr-demo-")

from PIL import Image  # noqa: E402
from PySide6.QtCore import QBuffer, QIODevice, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from restomgr.demo import populate  # noqa: E402
from restomgr.store import Store  # noqa: E402
from restomgr.ui import common  # noqa: E402

app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(common.STYLE)

from restomgr.ui import pos as pos_mod  # noqa: E402
from restomgr.ui.app import PAGES, MainWindow  # noqa: E402

TODAY = dt.date(2026, 12, 7)
path = os.path.join(os.environ["RESTOMGR_HOME"], "demo.db")
s = Store(path)
populate(s, days=30, today=TODAY)
for o in s.running_orders():                      # start from a calm floor: only two busy tables
    if o["kind"] != "dine_in" or o["id"] % 3:
        s.conn.execute("DELETE FROM orders WHERE id = ?", (o["id"],))
s.close()

W, H = 1280, 760
w = MainWindow(lambda: Store(path))
w.resize(W, H)
w.show()
frames = []        # (PIL image, ms)


def caption(img, text):
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    f = QFont()
    f.setPixelSize(20)
    f.setBold(True)
    p.setFont(f)
    tw = p.fontMetrics().horizontalAdvance(text) + 36
    p.setBrush(QColor(45, 42, 38, 235))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect((W - tw) // 2, H - 64, tw, 42, 10, 10)
    p.setPen(QColor("white"))
    p.drawText((W - tw) // 2, H - 64, tw, 42, Qt.AlignCenter, text)
    p.end()


def to_pil(qimg):
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    qimg.save(buf, "PNG")
    from io import BytesIO
    return Image.open(BytesIO(bytes(buf.data()))).convert("RGB")


def shot(text, ms=1600, widget=None):
    app.processEvents()
    img = (widget or w).grab().toImage().convertToFormat(QImage.Format_RGB32)
    if widget is not None:                        # a dialog: centre it over a dimmed main window
        base = w.grab().toImage().convertToFormat(QImage.Format_RGB32)
        p = QPainter(base)
        p.fillRect(base.rect(), QColor(0, 0, 0, 90))
        p.drawImage((W - img.width()) // 2, (H - img.height()) // 2 - 30, img)
        p.end()
        img = base
    if text:
        caption(img, text)
    frames.append((to_pil(img), ms))


def page(key):
    w.nav.setCurrentRow([k for k, *_ in PAGES].index(key))
    app.processEvents()


pos = w.pages["pos"]
pos.print_html = None
pos_mod.print_html = lambda *a, **k: None         # no printer in the demo
store = w.store
free = [t for t, o in store.table_status() if o is None]
shot("Tables at a glance: free, eating, billed", 1800)
pos.open_table(free[0]["id"])
shot("Tap a table to start an order", 1300)
names = {m["name"]: m["id"] for m in store.menu_items()}
for n in ("Masala Dosa", "Filter Coffee", "Masala Dosa", "Chicken Biryani", "Gulab Jamun (2 pcs)"):
    pos.add_item(names[n])
    shot("Tap menu items (veg / non-veg marked)", 650)
pos.search.setText("lassi")
shot("…or search by name or code", 1200)
pos._add_first()
shot("GST worked out per item, rounded to the rupee", 1700)
pos.print_kot()
shot("KOT sends only new items to the kitchen", 1500)
oid = pos.order_id
o = store.bill(oid)
d = pos_mod.PayDialog(w, o)
d.fields["cash"].setText("500")
d.fields["upi"].set_value(o["total"] - 50000 if o["total"] > 50000 else None)
d.resize(460, 330)
d.show()
d._update()
shot("Split payment: cash + UPI, change shown", 2000, d)
parts = d.parts()
d.close()
store.pay(oid, parts)
pos.order_id = None
pos.refresh()
shot("Paid. The table is free again", 1300)
page("bills")
shot("Every bill numbered per financial year", 1700)
page("day")
shot("Day closing: expected vs counted cash", 1800)
page("expenses")
shot("Expenses with supplier GSTIN and receipt photos", 1700)
page("reports")
shot("Profit, GST and daily sales, exported to Excel", 2400)
w.pages["reports"].tabs.setCurrentIndex(1)
shot("GST summary by rate for your accountant", 2000)

out = os.path.join(ROOT, "docs", "demo.gif")
small = [(im.resize((960, 570), Image.LANCZOS), ms) for im, ms in frames]
pal = [im.quantize(colors=128, method=Image.MEDIANCUT, dither=Image.NONE) for im, _ in small]
pal[0].save(out, save_all=True, append_images=pal[1:], duration=[ms for _im, ms in small], loop=0, optimize=True)
print("wrote", out, os.path.getsize(out) // 1024, "KB,", len(frames), "frames")

# social preview 1280x640: title on the left, a POS screenshot on the right
page("pos")
pos.open_table(free[1]["id"])
for n in ("Ghee Roast Dosa", "South Indian Thali", "Sweet Lassi", "Filter Coffee"):
    pos.add_item(names[n])
app.processEvents()
shot_img = w.grab().toImage().scaledToWidth(760, Qt.SmoothTransformation)
card = QImage(1280, 640, QImage.Format_RGB32)
card.fill(QColor("#2d2a26"))
p = QPainter(card)
p.setRenderHint(QPainter.Antialiasing)
icon = QImage(os.path.join(ROOT, "restomgr", "assets", "icon.png")).scaled(96, 96, Qt.KeepAspectRatio,
                                                                            Qt.SmoothTransformation)
p.drawImage(56, 70, icon)
p.setPen(QColor("white"))
f = QFont()
f.setPixelSize(52)
f.setBold(True)
p.setFont(f)
p.drawText(56, 190, 470, 140, Qt.TextWordWrap, "Restaurant Manager")
f.setPixelSize(24)
f.setBold(False)
p.setFont(f)
p.setPen(QColor("#e9e4dc"))
p.drawText(56, 340, 440, 200, Qt.TextWordWrap,
           "Offline POS, KOT, GST bills, expenses and profit reports for Indian restaurants.\n\nWindows · Linux · "
           "Raspberry Pi. Free and open source.")
p.drawImage(1280 - shot_img.width() + 40, (640 - shot_img.height()) // 2, shot_img)
p.end()
card.save(os.path.join(ROOT, "docs", "social-preview.png"))
print("wrote social-preview.png")
w.store.close()
