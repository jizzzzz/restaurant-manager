# AGENTS.md

Guidance for AI coding agents (Codex, Claude Code, Copilot, Cursor and others) and for people working on
Restaurant Manager. Read this and [CONTRIBUTING.md](CONTRIBUTING.md) before changing code.

## What this is

An offline point-of-sale and bookkeeping app for small Indian restaurants: orders and kitchen tickets
(KOT), GST tax invoices, expenses, day closing, and profit / GST reports with Excel export. Runs on
Windows, Linux and Raspberry Pi with no internet. Python 3.10+, PySide6 (Qt 6), SQLite.

## Setup and tests

```sh
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
QT_QPA_PLATFORM=offscreen .venv/bin/pytest -q
.venv/bin/python -m restomgr --demo          # run the app with demo data
```

- The tests need no printer and no display (the UI tests use Qt's offscreen platform).
- CI (`.github/workflows/build.yml`) runs the tests on every pull request and push to `main`, and
  builds the Windows installer and Linux build on `v*` tags.

## Layout

| Path | What |
| --- | --- |
| `restomgr/money.py`, `restomgr/gst.py` | paise arithmetic, Indian number format, the GST bill calculation, GSTIN check |
| `restomgr/db.py`, `restomgr/store.py` | SQLite schema and migrations; all business rules (no Qt), fully tested |
| `restomgr/reports.py`, `exports.py`, `receipts.py`, `backup.py` | reports, Excel/CSV, bill and KOT layout, backups |
| `restomgr/ui/` | PySide6 screens (`pos.py` orders, `pages.py`, `admin.py` settings and menu) |
| `restomgr/demo.py` | demo data generator |
| `tests/` | pytest suite |
| `packaging/` | PyInstaller spec, Windows installer script, icon |

## Rules

- **Money is integer paise everywhere.** Never use floats for amounts; use the helpers in `money.py`.
- **Every change to bills, GST or reports needs a test**, with the expected rupee and paise figures
  worked out by hand in the test.
- **GST rules must cite their source** (CGST Act section, notification number) in a comment or the PR.
  The app keeps records; it is not a filing tool, so don't add claims that it is.
- **Business rules stay in `store.py` / `gst.py` / `reports.py`, not in the Qt screens**, so they can be
  tested without a display.
- **Schema changes go through a migration in `db.py`**; existing databases must open and keep their data.
- Never commit real customer data, GSTINs, receipts or database files.
- Offline first: no feature may need the internet to take an order or print a bill.

## Picking an issue

Issues labelled [`good first issue`](https://github.com/jizzzzz/restaurant-manager/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22)
or [`help wanted`](https://github.com/jizzzzz/restaurant-manager/issues?q=is%3Aissue+is%3Aopen+label%3A%22help+wanted%22)
are open for contributors and say which files to touch and when they are done. Issue #1 (v0.2 forecasts)
is the maintainer's own work: ideas welcome, pull requests not. Comment before starting.

## Pull requests

- One focused change per PR; `pytest` must pass; tests for new behaviour.
- Say how you tested it, including the printer model if you changed receipts.
- AI-assisted pull requests are welcome when a person has reviewed and run the change; say so in the PR.
- By contributing you agree to release your work under the MIT licence.
