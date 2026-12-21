# Contributing

Thanks for helping! Bug reports, GST corrections, translations and printer reports are all welcome.

- **Bugs and ideas:** open an [issue](https://github.com/jizzzzz/restaurant-manager/issues/new/choose).
- **Questions:** use [Discussions](https://github.com/jizzzzz/restaurant-manager/discussions).
- **Code:** fork, make a branch, and open a pull request. Keep changes small and focused.

## Setup

```sh
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m restomgr --demo
QT_QPA_PLATFORM=offscreen .venv/bin/pytest -q
```

Please add or update tests for any change to bills, GST or reports, and make sure `pytest` passes.
Never commit real customer data, GSTINs or database files.

Setup, layout and the project rules are also in [AGENTS.md](AGENTS.md) (for people and AI agents).

By contributing you agree that your work is released under the [MIT licence](LICENSE).
