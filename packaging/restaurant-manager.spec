# PyInstaller spec: `pyinstaller packaging/restaurant-manager.spec` from the repo root.
# Windows: dist/RestaurantManager/RestaurantManager.exe   Linux: dist/RestaurantManager/RestaurantManager
import os
import sys

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
icon_png = os.path.join(ROOT, "restomgr", "assets", "icon.png")

a = Analysis(
    [os.path.join(ROOT, "packaging", "launch.py")],
    pathex=[ROOT],
    datas=[(icon_png, "restomgr/assets")],
    hiddenimports=["PySide6.QtCharts", "PySide6.QtPrintSupport"],
    excludes=["PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore", "PySide6.QtQuick",
              "PySide6.QtQml", "PySide6.QtMultimedia", "PySide6.QtPdf", "PySide6.QtNetwork", "tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="RestaurantManager", console=False,
          icon=icon_png if sys.platform == "win32" else None)
coll = COLLECT(exe, a.binaries, a.datas, name="RestaurantManager")
