# Changelog

Versions follow MAJOR.MINOR.PATCH. The number lives in the `VERSION` file and is shown in Settings → Data.
Bump it with each release: PATCH for fixes, MINOR for new features, MAJOR for changes that need action from you.
Changes that touch the database add a migration (see `db.py`), so upgrading keeps your data.

## 1.0.0
First numbered release.

### Added
- Dashboard is the first item in the menu and the landing page; unknown addresses open it too.
- Settings → General: default status for new items, default platform, currency (CAD, USD, EUR, GBP, AUD), and a "stale after N days" limit that highlights old stock.
- Settings → Catalog: categories, fields and dropdown lists in one tab.
- Settings → Platforms & fees: "Saved" feedback, usage counts, and archive/restore instead of delete for platforms in use.
- Settings → Data: counts and sizes, full backup download (database + photos), restore from a backup zip (saves a safety copy first), and CSV import with column mapping and a dry-run check.
- Version number in Settings → Data, in the API docs, and inside each backup.

### Changed
- Database schema v5 (v4: archivable platforms, v5: settings table). Existing databases upgrade automatically and keep a `.bak` copy.

### Fixed
- The Dashboard no longer shows the word "null" when a notice does not apply.
