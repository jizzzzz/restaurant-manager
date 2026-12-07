"""Main window: a side menu and one page per area. Start with `python -m restomgr` (add --demo for sample data)."""
import argparse
import os
import sys

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QFont, QIcon, QKeySequence
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow,
                               QMessageBox, QStackedWidget, QVBoxLayout, QWidget)

from .. import __version__, backup, paths
from ..store import Store
from .admin import MenuPage, ReportsPage, SettingsPage
from .common import STYLE, ask_pin
from .pages import BillsPage, DayPage, ExpensesPage
from .pos import PosPage

PAGES = [("pos", "Orders (POS)", False), ("bills", "Bills", False), ("expenses", "Expenses", False),
         ("day", "Day closing", False), ("reports", "Reports", True), ("menu", "Menu & tables", True),
         ("settings", "Settings", True)]


class MainWindow(QMainWindow):
    def __init__(self, store_factory):
        super().__init__()
        self.store_factory = store_factory
        self.store = store_factory()
        self.unlocked = False
        self.setWindowTitle("Restaurant Manager")
        self.resize(1360, 820)
        central = QWidget()
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        side = QWidget()
        side.setFixedWidth(200)
        side.setStyleSheet("background: #2d2a26;")
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)
        self.brand = QLabel()
        self.brand.setObjectName("brand")
        self.brand.setWordWrap(True)
        sub = QLabel("Restaurant Manager %s" % __version__)
        sub.setObjectName("brandSub")
        sl.addWidget(self.brand)
        sl.addWidget(sub)
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        for key, label, locked in PAGES:
            it = QListWidgetItem(label + ("  (PIN)" if locked and self.store.pin_required() else ""))
            it.setData(Qt.UserRole, key)
            it.setSizeHint(QSize(0, 46))
            self.nav.addItem(it)
        sl.addWidget(self.nav, 1)
        outer.addWidget(side)
        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        self._build_pages()
        self.nav.currentRowChanged.connect(self._go)
        self.nav.setCurrentRow(0)
        for i, (key, _label, _l) in enumerate(PAGES):
            a = QAction(self)
            a.setShortcut(QKeySequence("F%d" % (i + 1)))
            a.triggered.connect(lambda _=False, i=i: self.nav.setCurrentRow(i))
            self.addAction(a)
        self._daily_backup()
        self.backup_timer = QTimer(self)
        self.backup_timer.timeout.connect(self._daily_backup)
        self.backup_timer.start(60 * 60 * 1000)

    def _build_pages(self):
        while self.stack.count():
            w = self.stack.widget(0)
            self.stack.removeWidget(w)
            w.deleteLater()
        s = self.store
        self.pages = {"pos": PosPage(s), "bills": BillsPage(s), "expenses": ExpensesPage(s), "day": DayPage(s),
                      "reports": ReportsPage(s), "menu": MenuPage(s), "settings": SettingsPage(s)}
        for key, _label, _l in PAGES:
            self.stack.addWidget(self.pages[key])
        self.pages["menu"].changed.connect(self.pages["pos"].reload)
        self.pages["settings"].changed.connect(self._settings_changed)
        self.pages["settings"].restored.connect(self._reopen)
        self._settings_changed()

    def _settings_changed(self):
        self.brand.setText(self.store.setting("restaurant_name") or "Restaurant")
        for i, (_key, label, locked) in enumerate(PAGES):
            self.nav.item(i).setText(label + ("  (PIN)" if locked and self.store.pin_required() and not self.unlocked
                                              else ""))

    def _go(self, row):
        key, _label, locked = PAGES[row]
        if locked and not self.unlocked and self.store.pin_required():
            if not ask_pin(self, self.store, "%s needs the manager PIN." % PAGES[row][1]):
                self.nav.blockSignals(True)
                self.nav.setCurrentRow(self.stack.currentIndex())
                self.nav.blockSignals(False)
                return
            self.unlocked = True
            self._settings_changed()
        page = self.pages[key]
        if key == "settings":
            page.refresh_backups()
        elif key == "menu":
            page.refresh()
        elif hasattr(page, "refresh"):
            page.refresh()                           # figures may have changed on another page
        if key == "pos":
            self.unlocked = False                    # back at the till: lock again
            self._settings_changed()
        self.stack.setCurrentWidget(page)

    def _daily_backup(self):
        try:
            backup.daily(self.store.conn, paths.backups_dir(), self.store.setting_int("backup_keep", 30))
        except Exception as e:                    # noqa: BLE001 - never stop the till over a backup
            self.statusBar().showMessage("Backup failed: %s" % e, 15000)

    def _reopen(self):
        try:
            self.store = self.store_factory()
        except Exception as e:                    # noqa: BLE001
            QMessageBox.critical(self, "Restaurant Manager", "Could not open the restored data: %s" % e)
            raise
        self._build_pages()
        self.nav.setCurrentRow(0)
        QMessageBox.information(self, "Restaurant Manager", "The backup was restored.")

    def closeEvent(self, event):
        running = self.store.running_orders()
        if running and QMessageBox.question(
                self, "Restaurant Manager", "%d order(s) are still running. They stay saved and will be here next "
                "time. Close anyway?" % len(running)) != QMessageBox.Yes:
            event.ignore()
            return
        try:
            backup.make(self.store.conn, paths.backups_dir(), self.store.setting_int("backup_keep", 30))
        except Exception:                         # noqa: BLE001
            pass
        self.store.close()
        event.accept()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="restaurant-manager")
    ap.add_argument("--demo", action="store_true", help="use a separate demo database with sample data")
    ap.add_argument("--data", help="data folder (default: per-user app data folder)")
    args, qt_args = ap.parse_known_args(argv if argv is not None else sys.argv[1:])
    if args.data:
        os.environ["RESTOMGR_HOME"] = os.path.abspath(args.data)
    elif args.demo:
        os.environ["RESTOMGR_HOME"] = os.path.join(paths.data_dir(), "demo")
    app = QApplication([sys.argv[0]] + qt_args)
    app.setApplicationName("Restaurant Manager")
    app.setOrganizationName("RestaurantManager")
    app.setDesktopFileName("restaurant-manager")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    icon = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "icon.png")
    if os.path.exists(icon):
        app.setWindowIcon(QIcon(icon))
    if sys.platform == "win32":
        app.setFont(QFont("Segoe UI", 10))

    def factory():
        if args.demo and not args.data:
            from ..demo import ensure
            return ensure(paths.db_path())
        return Store(paths.db_path())

    try:
        w = MainWindow(factory)
    except RuntimeError as e:
        QMessageBox.critical(None, "Restaurant Manager", str(e))
        return 1
    w.show()
    return app.exec()
