"""Backups: a consistent copy of the database (SQLite online backup), daily and on demand."""
import datetime as dt
import os
import sqlite3

PREFIX = "restaurant-"


def make(conn, folder, keep=30, label=None):
    """Copies the live database to folder/restaurant-YYYYmmdd-HHMMSS.db; keeps the newest `keep`."""
    os.makedirs(folder, exist_ok=True)
    name = PREFIX + (label or dt.datetime.now().strftime("%Y%m%d-%H%M%S")) + ".db"
    path = os.path.join(folder, name)
    tmp = path + ".part"
    dest = sqlite3.connect(tmp)
    try:
        conn.backup(dest)
    finally:
        dest.close()
    os.replace(tmp, path)
    prune(folder, keep)
    return path


def listing(folder):
    if not os.path.isdir(folder):
        return []
    paths = [os.path.join(folder, n) for n in os.listdir(folder) if n.startswith(PREFIX) and n.endswith(".db")]
    return sorted(paths, key=lambda p: (os.path.getmtime(p), p), reverse=True)     # newest first


def prune(folder, keep):
    for path in listing(folder)[max(1, keep):]:
        try:
            os.remove(path)
        except OSError:
            pass


def daily(conn, folder, keep=30, today=None):
    """Makes today's backup unless one exists. Returns the path made, or None."""
    stamp = (today or dt.date.today()).strftime("%Y%m%d")
    if any(os.path.basename(p).startswith(PREFIX + stamp) for p in listing(folder)):
        return None
    return make(conn, folder, keep)


def check(path):
    """True if the file is a readable database made by this app."""
    try:
        c = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
        try:
            ok = c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            c.execute("SELECT 1 FROM orders LIMIT 1")
            return ok
        finally:
            c.close()
    except sqlite3.Error:
        return False


def restore(backup_path, live_path):
    """Replaces the live database with a backup (the app must reopen it afterwards).
    The current database is kept next to it as *.before-restore."""
    if not check(backup_path):
        raise ValueError("That file is not a valid Restaurant Manager backup.")
    if os.path.exists(live_path):
        os.replace(live_path, live_path + ".before-restore")
    for ext in ("-wal", "-shm"):
        try:
            os.remove(live_path + ext)
        except OSError:
            pass
    src = sqlite3.connect("file:%s?mode=ro" % backup_path, uri=True)
    dest = sqlite3.connect(live_path)
    try:
        src.backup(dest)
    finally:
        src.close()
        dest.close()
