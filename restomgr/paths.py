"""Where the data lives: one folder per user, the same layout on Windows and Linux.

Windows: %APPDATA%\\RestaurantManager      Linux: ~/.local/share/restaurant-manager
Override with the RESTOMGR_HOME environment variable (tests, portable installs).
"""
import os
import sys

APP_NAME = "Restaurant Manager"


def data_dir():
    env = os.environ.get("RESTOMGR_HOME")
    if env:
        base = env
    elif sys.platform == "win32":
        base = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "RestaurantManager")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support/RestaurantManager")
    else:
        base = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"),
                            "restaurant-manager")
    os.makedirs(base, exist_ok=True)
    return base


def db_path():
    return os.path.join(data_dir(), "restaurant.db")


def backups_dir():
    d = os.path.join(data_dir(), "backups")
    os.makedirs(d, exist_ok=True)
    return d


def receipts_dir():
    d = os.path.join(data_dir(), "receipts")
    os.makedirs(d, exist_ok=True)
    return d
