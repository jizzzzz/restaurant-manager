import datetime as dt

import pytest

from restomgr.store import Store


class Clock:
    def __init__(self, when):
        self.now = when

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock(dt.datetime(2026, 12, 7, 13, 0, 0))


@pytest.fixture
def store(tmp_path, monkeypatch, clock):
    monkeypatch.setenv("RESTOMGR_HOME", str(tmp_path / "home"))
    s = Store(str(tmp_path / "test.db"), clock=clock)
    yield s
    s.close()


@pytest.fixture
def menu(store):
    """A small menu: two 5% items and one 18% item (prices incl. GST)."""
    cat = store.save_category("Mains")
    return {
        "dosa": store.save_item("Masala Dosa", 12000, 500, cat),
        "thali": store.save_item("Veg Thali", 25000, 500, cat),
        "water": store.save_item("Mineral Water", 2000, 1800, cat),
    }
