# Changelog

All notable changes to NetLanding. Release notes on GitHub are taken from the matching `## vX.Y.Z` section.

## [Unreleased]

- Changed: status colors follow the money's progress (amber pending, blue available, purple withdrawn, green in bank), matching on the dashboard.
- Changed: simpler Entries table: date first, net right-aligned with gross under it only when different, source under the project name, no striping, narrower layout, delete icon on row hover.
- Fixed: the dashboard expiry warning now keeps showing entries that expired but were never withdrawn.
- Changed: multi-currency totals are now converted with a per-entry exchange rate (asked only for non-home-currency entries); entries without a rate are left out of totals and flagged on the dashboard.
- Changed: home currency can't change once entries have exchange rates; currency is a typed 3-letter code (any currency works) instead of a fixed list, and new entries default to your home currency.
- Fixed: backup file names with a trailing newline or non-ASCII digits are no longer accepted.
- Fixed: clearing a required entry field (name, amount, currency, status) now gives a validation error instead of a server error.
- Fixed: the dashboard's default month follows your local date, not UTC, and no longer uses a call removed in future Python versions.
- Python 3.13 and 3.14 support; dependency versions are now ranges instead of exact pins, and the unused `aiofiles` is dropped.

## v0.2.0 - 2026-09-29

- Tagging `vX.Y.Z` runs tests, checks the frontend build, publishes to PyPI and creates the GitHub release (GitHub Actions).
- The frontend build is checked (content hash) and rebuilt when stale on `netlanding` start from a checkout and on every `uv build`/`python -m build`.
- Income sources can store a usual fee (%) and days to clear.
- Automatic database snapshots and JSON/CSV export (Settings, CLI).
- Import and restore from the UI: preview, merge or replace, with an automatic safety snapshot and Undo.
- Cleaner CLI: quiet output with `--log` for debugging, opens the browser, detects an already-running server, and adds `netlanding stop`.
- Custom dropdowns, date picker with fast typing, and amount inputs replace native browser controls.
- Redesigned dashboard (month navigation, money-flow chart, timeline, withdraw list) with a new app-wide theme.
- New project icon replaces the temporary favicon and logo (SVG, ICO, PNG, web manifest).

## v0.1.1 - 2026-06-02

- Fixed: the database is now stored in `~/.netlanding/` (or `$NETLANDING_DATA_DIR`) instead of the current working directory, so your data no longer depends on where you launch `netlanding` from.

## v0.1.0 - 2026-05-02

Initial public release.

- Dashboard with the income pipeline (Pending, Available, Withdrawn, In Bank), fee tracking, per-source breakdown, average days to clear and an expiry warning.
- Entries table with search, filters, sorting, inline edit and delete, and pagination.
- Entry modal with live net income calculation and status-driven fields.
- Settings for income sources, bank accounts and base display currency.
- Local SQLite storage; the React UI is bundled and served by FastAPI, installable with `pip install netlanding`.
