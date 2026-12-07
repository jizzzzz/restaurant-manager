<p align="center"><img src="restomgr/assets/icon.png" width="96" alt=""></p>

<h1 align="center">Restaurant Manager</h1>

<p align="center">
  <a href="https://github.com/jizzzzz/restaurant-manager/releases/latest"><img alt="Release" src="https://img.shields.io/github/v/release/jizzzzz/restaurant-manager?style=flat-square&color=b5482b"></a>
  <a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-2d2a26?style=flat-square"></a>
  <img alt="Windows | Linux | Raspberry Pi" src="https://img.shields.io/badge/runs%20on-Windows%20%7C%20Linux%20%7C%20Raspberry%20Pi-555?style=flat-square">
  <img alt="Python and Qt" src="https://img.shields.io/badge/Python%20%2B%20Qt%206-PySide6-3776AB?style=flat-square&logo=python&logoColor=white">
</p>

An offline point-of-sale (POS), expenses and profit app for Indian restaurants. It works in rupees
and handles GST. It runs on one Windows or Linux PC (Raspberry Pi included), and all data stays on
that PC. It needs no internet, cloud account or subscription. It is free and open source.

![Taking an order, splitting the payment, then the bills, day closing and reports](docs/demo.gif)

## What it does

| Area | Features |
| --- | --- |
| **Orders (POS)** | Dine-in by table, takeaway, delivery and online orders (Swiggy, Zomato…). Menu buttons by category, search by name or code, open items, kitchen notes. Kitchen tickets (KOT) list only the items not yet sent. Discounts, customer details with B2B GSTIN, table moves |
| **Bills** | Tax invoice with CGST/SGST split, rounding to the rupee, and FSSAI number and GSTIN on the bill. Bill numbers run in order per financial year (`2026-27/000001`). Prints on 58/80 mm thermal printers or A4. Split payments (cash, UPI, card) with change worked out. Search, reprint and cancel with a reason |
| **Expenses** | Date, category, supplier with GSTIN, invoice number, GST part, payment method, and a photo or PDF of the receipt |
| **Day closing** | Takings by payment type, other income (catering…), expected cash in the drawer against the cash counted, with any difference recorded |
| **Reports** | Today, month, financial year or any range. Net sales, GST collected, expenses, profit, average bill, cancelled bills. Daily chart, GST summary by rate, sales mix, top items, expenses by category. **Export to Excel** (7 sheets for the accountant) or CSV |
| **Safety** | Manager PIN (salted hash) for discounts, cancellations, reducing items already sent to the kitchen, reports, menu and settings. Automatic daily backup and a backup on exit, with restore |

![Reports](docs/screenshots/reports.png)

### GST rules built in

- Restaurant service (SAC 996331) is 5% without input tax credit. Hotel restaurants can choose the
  18% scheme with credit in Settings. The rate is set per item, so packaged goods can be 18%.
- Menu prices can include or exclude GST. Intra-state supply is split equally into CGST and SGST.
- A bill discount is shared across the lines before tax.
- On orders through Swiggy, Zomato and other delivery apps, the app pays the GST under section 9(5).
  Those bills carry no GST and are printed as a *Bill of Supply*.
- Profit uses net sales without GST. Purchase GST counts as a cost unless the 18% scheme with
  input tax credit is on.

Money is stored as whole paise (integers), so totals never drift. Amounts are shown in the Indian
style: ₹12,34,567.00.

This app helps you keep records. It is not a GST filing tool: check the figures with your
accountant before filing returns.

## Install

### Raspberry Pi (64-bit Raspberry Pi OS)

Download `RestaurantManager-raspberrypi-arm64.tar.gz` from the
[latest release](https://github.com/jizzzzz/restaurant-manager/releases/latest), then run:

```sh
tar xzf RestaurantManager-raspberrypi-arm64.tar.gz
./RestaurantManager/RestaurantManager --demo      # drop --demo for your real data
```

### Windows

Download `RestaurantManager-Setup-x.y.z.exe` from the
[latest release](https://github.com/jizzzzz/restaurant-manager/releases/latest) and run it. It needs no
administrator rights and adds Start-menu shortcuts, including one with demo data. Windows SmartScreen may
warn that the publisher is unknown, because the installer isn't code-signed yet: choose *More info*, then
*Run anyway*.

### Linux (x86_64 PCs)

Download `RestaurantManager-linux-x86_64.tar.gz` from the release, extract it, and run
`./RestaurantManager/RestaurantManager`.

### Linux from source (Ubuntu, Debian, Fedora, Raspberry Pi OS…)

```sh
git clone <this repo> restaurant-manager
cd restaurant-manager
sh packaging/install-linux.sh        # needs python3 and python3-venv
restaurant-manager                   # or start it from the app menu
```

### Try it with demo data

`restaurant-manager --demo` (or the "demo data" shortcut on Windows) opens a separate demo
database. It holds a sample South Indian menu, ten tables and a month of orders and expenses. Your
real data isn't touched.

## Where the data lives

| System | Folder |
| --- | --- |
| Windows | `%APPDATA%\RestaurantManager` |
| Linux | `~/.local/share/restaurant-manager` |

The folder holds `restaurant.db` (SQLite), `backups/` and `receipts/`. Copy `backups/` to a USB
stick or a cloud drive now and then. Use `--data <folder>` for a portable install, for example on a
USB stick.

## Keyboard

`F1` Orders · `F2` Bills · `F3` Expenses · `F4` Day closing · `F5` Reports · `F6` Menu & tables ·
`F7` Settings. In Orders, type in the search box and press Enter to add the first match.

## First steps

1. **Settings:** enter the restaurant name, address, GSTIN and FSSAI number. Choose whether menu
   prices include GST, and the bill paper width. Set a manager PIN.
2. **Menu & tables:** add categories and items. *Import CSV* takes rows of
   `name, price, category, gst %, veg (yes/no), code`. Use *Add several* for tables T1…Tn.
3. **Orders:** pick a table or start a takeaway. Tap items, print the KOT, then press **Pay**.
4. At the end of the day, open **Day closing**, count the cash and press *Close the day*.

## Development

```sh
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m restomgr --demo
QT_QPA_PLATFORM=offscreen .venv/bin/pytest -q      # 43 tests, including the UI on an offscreen display
```

| Module | Purpose |
| --- | --- |
| `restomgr/money.py`, `gst.py` | Paise arithmetic, Indian number format, the GST bill calculation, GSTIN check |
| `restomgr/db.py`, `store.py` | SQLite schema and migrations; all business rules (no Qt), fully tested |
| `restomgr/reports.py`, `exports.py`, `receipts.py`, `backup.py` | Reports, Excel/CSV, bill and KOT layout, backups |
| `restomgr/ui/` | PySide6 (Qt 6) screens |

### Building

- **Windows installer:** `pip install ".[build]"`, then `python packaging/make_ico.py`, then
  `pyinstaller packaging/restaurant-manager.spec`, then `iscc packaging/installer.iss` (Inno Setup).
- **Linux folder build:** `pyinstaller packaging/restaurant-manager.spec` gives
  `dist/RestaurantManager/RestaurantManager`.
- **GitHub Actions** (`.github/workflows/build.yml`) runs the tests and builds the Windows installer
  and the Linux x86_64 build on every `v*` tag, or on demand. Tagged builds are attached to the release.

## Licence

[MIT](LICENSE). Bug reports and pull requests are welcome. If it's useful to your restaurant or your
clients, a ⭐ helps other people find it.
