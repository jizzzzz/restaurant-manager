"""Small shared widgets and helpers for the UI."""
import datetime as dt

from PySide6.QtCore import QDate, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QTextDocument
from PySide6.QtPrintSupport import QPrintDialog, QPrinter, QPrintPreviewDialog
from PySide6.QtWidgets import (QAbstractItemView, QDateEdit, QDialog, QDialogButtonBox, QFrame, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QLineEdit, QMessageBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

from .. import money
from ..store import StoreError

ACCENT = "#b5482b"

STYLE = """
QWidget { font-size: 10.5pt; }
QMainWindow, QDialog { background: #f6f3ef; }
#nav { background: #2d2a26; border: none; color: #e9e4dc; font-size: 11pt; outline: 0; }
#nav::item { padding: 12px 16px; border-left: 4px solid transparent; }
#nav::item:selected { background: #3d3934; border-left: 4px solid %(a)s; color: white; }
#nav::item:hover:!selected { background: #36322d; }
#brand { background: #2d2a26; color: white; font-size: 13pt; font-weight: bold; padding: 14px 16px 6px 16px; }
#brandSub { background: #2d2a26; color: #a59d92; padding: 0 16px 12px 16px; font-size: 9pt; }
QPushButton { background: white; border: 1px solid #cfc7bc; border-radius: 6px; padding: 6px 12px; }
QPushButton:hover { border-color: %(a)s; }
QPushButton:pressed { background: #efe8df; }
QPushButton:disabled { color: #aaa; background: #f0ede9; }
QPushButton[primary="true"] { background: %(a)s; color: white; border-color: %(a)s; font-weight: bold; }
QPushButton[primary="true"]:hover { background: #9c3c22; }
QPushButton[danger="true"] { color: #a32020; }
QPushButton[item="true"] { text-align: left; padding: 8px; min-height: 46px; font-weight: 600; }
QPushButton[table="free"] { background: #e7f3e9; border-color: #8cbf95; min-height: 54px; font-weight: bold; }
QPushButton[table="busy"] { background: #fde9dc; border-color: %(a)s; min-height: 54px; font-weight: bold; }
QPushButton[table="billed"] { background: #fff3c4; border-color: #c9a227; min-height: 54px; font-weight: bold; }
QPushButton:checked { background: %(a)s; color: white; border-color: %(a)s; }
QLineEdit, QPlainTextEdit { background: white; border: 1px solid #cfc7bc;
    border-radius: 5px; padding: 4px 6px; }
QLineEdit:focus, QPlainTextEdit:focus { border-color: %(a)s; }
QComboBox, QDateEdit, QSpinBox { min-height: 24px; }
QTableWidget { background: white; border: 1px solid #ddd5ca; gridline-color: #eee7de;
    selection-background-color: #f3d9cf; selection-color: black; }
QHeaderView::section { background: #efe9e1; border: none; border-bottom: 1px solid #ddd5ca; padding: 5px;
    font-weight: bold; }
QFrame#card { background: white; border: 1px solid #e3dbd0; border-radius: 8px; }
QLabel#cardTitle { color: #7a7167; font-size: 9pt; }
QLabel#cardValue { font-size: 16pt; font-weight: bold; }
QLabel#h1 { font-size: 15pt; font-weight: bold; }
QLabel#total { font-size: 20pt; font-weight: bold; color: %(a)s; }
QLabel#muted { color: #7a7167; }
QTabWidget::pane { border: 1px solid #ddd5ca; background: white; border-radius: 4px; }
QTabBar::tab { padding: 7px 14px; background: #ece5dc; border-top-left-radius: 5px; border-top-right-radius: 5px;
    margin-right: 2px; }
QTabBar::tab:selected { background: white; font-weight: bold; }
QGroupBox { font-weight: bold; border: 1px solid #ddd5ca; border-radius: 6px; margin-top: 12px; background: white; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
""" % {"a": ACCENT}


def btn_props(button, **props):
    for k, v in props.items():
        button.setProperty(k, v)
    button.style().unpolish(button)
    button.style().polish(button)
    return button


class MoneyEdit(QLineEdit):
    """A rupee amount field; value() returns paise or None."""

    def __init__(self, paise=None, parent=None, allow_negative=False):
        super().__init__(parent)
        self.allow_negative = allow_negative
        self.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setPlaceholderText("0.00")
        if paise is not None:
            self.set_value(paise)

    def set_value(self, paise):
        self.setText(money.plain(paise) if paise is not None else "")

    def value(self, default=None):
        t = self.text().strip()
        if not t:
            return default
        try:
            v = money.to_paise(t)
        except ValueError:
            return None
        if v < 0 and not self.allow_negative:
            return None
        return v


def to_qdate(iso):
    return QDate.fromString(iso, "yyyy-MM-dd")


def from_qdate(qd):
    return qd.toString("yyyy-MM-dd")


def date_edit(iso=None):
    w = QDateEdit()
    w.setCalendarPopup(True)
    w.setDisplayFormat("dd-MM-yyyy")
    w.setDate(to_qdate(iso) if iso else QDate.currentDate())
    return w


def nice_date(iso):
    try:
        return dt.date.fromisoformat(iso).strftime("%d %b %Y")
    except (TypeError, ValueError):
        return iso or ""


def nice_time(stamp):
    try:
        return dt.datetime.fromisoformat(stamp).strftime("%d-%m %H:%M")
    except (TypeError, ValueError):
        return stamp or ""


def table(headers, stretch=None, numeric=()):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setAlternatingRowColors(False)
    h = t.horizontalHeader()
    h.setSectionResizeMode(QHeaderView.ResizeToContents)
    if stretch is not None:
        h.setSectionResizeMode(stretch, QHeaderView.Stretch)
    t._numeric = set(numeric)
    return t


def fill(t, rows, data=None):
    """rows: list of tuples of display values; data: optional per-row value stored in column 0."""
    t.setRowCount(0)
    t.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            item = QTableWidgetItem("" if value is None else str(value))
            if c in t._numeric:
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if c == 0 and data is not None:
                item.setData(Qt.UserRole, data[r])
            t.setItem(r, c, item)


def selected_data(t):
    r = t.currentRow()
    if r < 0 or t.item(r, 0) is None:
        return None
    return t.item(r, 0).data(Qt.UserRole)


def card(title, value=""):
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(14, 10, 14, 10)
    a = QLabel(title)
    a.setObjectName("cardTitle")
    b = QLabel(value)
    b.setObjectName("cardValue")
    lay.addWidget(a)
    lay.addWidget(b)
    f.value_label = b
    return f


def h1(text):
    lab = QLabel(text)
    lab.setObjectName("h1")
    return lab


def error(parent, text):
    QMessageBox.warning(parent, "Restaurant Manager", text)


def info(parent, text):
    QMessageBox.information(parent, "Restaurant Manager", text)


def confirm(parent, text, yes="Yes"):
    box = QMessageBox(QMessageBox.Question, "Restaurant Manager", text, QMessageBox.NoButton, parent)
    y = box.addButton(yes, QMessageBox.AcceptRole)
    box.addButton("Cancel", QMessageBox.RejectRole)
    box.exec()
    return box.clickedButton() is y


def guard(parent, fn, *args, **kwargs):
    """Runs fn; a StoreError becomes a message box. Returns (ok, result)."""
    try:
        return True, fn(*args, **kwargs)
    except StoreError as e:
        error(parent, str(e))
        return False, None


def ask_pin(parent, store, why="This needs the manager PIN."):
    if not store.pin_required():
        return True
    pin, ok = QInputDialog.getText(parent, "Manager PIN", why, QLineEdit.Password)
    if not ok:
        return False
    if store.check_pin(pin):
        return True
    error(parent, "Wrong PIN.")
    return False


def _document(html, paper_mm):
    doc = QTextDocument()
    f = QFont("DejaVu Sans Mono")
    f.setStyleHint(QFont.Monospace)
    f.setPointSizeF(9)
    doc.setDefaultFont(f)
    doc.setHtml(html)
    if paper_mm:
        doc.setTextWidth(paper_mm / 25.4 * 96 - 8)
    return doc


def print_html(parent, html, paper_mm=80, preview=False):
    """Prints a bill or KOT. A thermal printer is just a normal printer here (its driver sets the paper)."""
    printer = QPrinter(QPrinter.HighResolution)
    doc = _document(html, None)
    if preview:
        dlg = QPrintPreviewDialog(printer, parent)
        dlg.paintRequested.connect(lambda p: doc.print_(p))
        dlg.resize(560, 760)
        dlg.exec()
        return
    dlg = QPrintDialog(printer, parent)
    if dlg.exec() == QDialog.Accepted:
        doc.print_(printer)


def html_dialog(parent, title, html, paper_mm=80):
    """Shows a bill on screen with Print / Preview buttons."""
    from PySide6.QtWidgets import QPushButton, QTextBrowser
    d = QDialog(parent)
    d.setWindowTitle(title)
    lay = QVBoxLayout(d)
    view = QTextBrowser()
    view.setDocument(_document(html, None))
    view.setMinimumSize(420, 560)
    lay.addWidget(view)
    row = QHBoxLayout()
    for label, pv in (("Preview…", True), ("Print…", False)):
        b = QPushButton(label)
        b.clicked.connect(lambda _=False, pv=pv: print_html(d, html, paper_mm, preview=pv))
        row.addWidget(b)
    row.addStretch()
    bb = QDialogButtonBox(QDialogButtonBox.Close)
    bb.rejected.connect(d.reject)
    row.addWidget(bb)
    lay.addLayout(row)
    d.exec()


def open_path(path):
    QDesktopServices.openUrl(QUrl.fromLocalFile(path))
