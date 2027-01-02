# Flipr

Self-hosted inventory tracker for reselling computers, laptops and accessories.
Track what you have, specs, photos, asking price, listings and sales — with automatic fee and profit
calculation. Responsive: works on desktop and phone.

## Features
- One shared library of fields (like spreadsheet columns) that any category can show: create a field once, tick the categories that use it
- Dynamic dropdowns: type to search, or **+ Add** a new option on the spot
- Every item gets a unique asset tag (FL-000042): type it in the search box to jump straight to the item
- Print QR code labels (sheet of 30, plain paper, label printer or 4 x 6): scanning a label with a phone opens the item
- Manage lists: rename, archive, merge duplicates, reorder (Settings)
- Settings → Data: download / restore a full backup (database + photos), export CSV, and import items from a CSV (map the columns, check, then import)
- Photos per item (camera/gallery on phone incl. iPhone HEIC, drag & drop on desktop), cover photo, lightbox, download as a zip (one item, or the ticked items in Inventory)
- Listings per platform (eBay.ca, Facebook, …) with links
- **Partial-quantity sales:** sell 4 of 10 RAM sticks now and the rest later; stock and status follow automatically
- Live fee, net proceeds and profit when recording a sale (money stored as whole cents — no rounding drift)
- Dashboard: a list of what needs attention (no cost, no photos...), stock value and what is listed now, monthly sales/profit, oldest unsold, per-platform totals
- "Copy listing text" (with your listing notes; internal notes stay private) and "✨ Auto" title from the specs
- CSV export (opens correctly in Excel, accents included); optional password; installable as a phone home-screen app
- One SQLite file + a photos folder. Changes to an item save by themselves (with an undo); a new item is added when you press Save.

Full setup guide (Docker, plain Python/systemd, HTTPS, backups, troubleshooting): see [INSTALL.md](INSTALL.md).

## Quick start (Docker)
```bash
git clone <your-repo-url> flipr
cd flipr
docker compose up -d --build
```
Open `http://<server-ip>:8000`.

The container runs as an unprivileged user (uid 1000 by default). If it can't write to `./data`:
```bash
sudo chown -R 1000:1000 data          # or: FLIPR_UID=$(id -u) FLIPR_GID=$(id -g) docker compose up -d
```

### Configuration
Edit `docker-compose.yml`:

| Setting | What it does |
|---|---|
| `APP_PASSWORD` | Uncomment to require a login (HTTP basic auth, any username). |
| `TZ` | Time zone (default `America/Toronto`). |
| `MAX_UPLOAD_MB` | Largest single photo accepted (default 25). |
| `MAX_RESTORE_MB` | Largest backup zip that can be restored from Settings → Data (default 2048). |
| `ports` | Change `8000:8000` to use another host port. |
| `./data:/data` | Database and photos. Back this folder up. (`:Z` is for SELinux hosts like RHEL; harmless elsewhere.) |
| `FLIPR_UID` / `FLIPR_GID` | Run as the user that owns `./data` (default 1000). |

### HTTPS (recommended if you use a password or leave your LAN)
Put a reverse proxy in front. Example with Caddy (untested sample — adjust names/ports):
```
flipr.lan {
    tls internal
    reverse_proxy 127.0.0.1:8000
}
```
Photos upload one per request, but a proxy can still cap a single photo ("content too large" / HTTP 413). nginx: `client_max_body_size 30m;`. Nginx Proxy Manager: add that line under Advanced. Cloudflare's free plan allows 100 MB.

Some browser features (one-click copy, home-screen install) need HTTPS; Flipr falls back gracefully over plain http.

## Run without Docker
```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```
Data goes to `./data` (override with the `DATA_DIR` environment variable).

## First-time setup in the app
1. **Settings → Platforms & fees:** the defaults (eBay.ca 13% + $0.30, Facebook 0%) are placeholders — set your real rates.
2. **Settings → Catalog → Fields:** add fields once and tick which categories use them. **Catalog → Categories:** order them, mark "in title", or start a new category by copying another.
3. **Settings → Data → Import from CSV:** moving from a spreadsheet? Save it as CSV, map the columns, press *Check*, then *Import*. Create your categories (and the fields they need) first.
4. **Settings → Catalog → Dropdown lists:** pre-load brands, CPUs, etc., or just add them as you enter items.
4. Add your first item with **＋ Add item**.

## How stock and money work
- **Laptops and computers: one entry per piece**, each with its own asset tag, serial number, specs, price and sale.
  Inventory shows laptops of the same model as one line; open it to see each of them. *Add more like this* on an item copies it, one entry per serial number.
  Tick several and press *Change…* to give them the same price, status, condition or shelf.
- **RAM, cables and other parts: one entry with a quantity.** Each sale takes some; the rest stay in stock.
  You choose this per category (Settings → Catalog → Categories, *One entry per piece*).
- When everything is sold the item becomes **Sold** (or **Shipped** once all its sales are marked shipped).
  Sold/Shipped are never set by hand — record or delete a sale instead.
- Cost, asking price and lowest offer are **per piece**; a sale's price is the **total** received for the pieces in that sale.
- Fee = (sold price + shipping paid by buyer) × fee % + fixed fee (you can type your own total per sale).
- Profit = sold price + shipping paid by buyer − fees − your shipping cost − ((cost + other costs) × pieces sold). *Other costs* are parts, repairs or shipping you paid to get the item.

## Versions
The running version is shown in **Settings → Data** (and in `/docs`). It comes from the `VERSION` file; what changed is in [CHANGELOG.md](CHANGELOG.md).
To cut a release: edit `VERSION` and `CHANGELOG.md`, commit, then `git tag v1.0.0 && git push --tags`.

## Backup, restore, update
Flipr uses SQLite in WAL mode, so back up the **whole `data` folder** (it holds `inventory.db`, `-wal`/`-shm` files and `photos/`).
```bash
docker compose stop && tar czf flipr-backup-$(date +%F).tgz data && docker compose start
# restore: stop, extract the archive so ./data holds inventory.db and photos/, start
# update (pulls from GitHub, rebuilds, restarts)
./upgrade.sh
```
Or use **Settings → Data**: *Download backup* (zip of database + photos) and *Restore from backup…* (saves a safety copy first, in `data/safety/`).

**Upgrading from an older Flipr:** the first start converts the database automatically (since 2.0.0: one entry per laptop)
and keeps your old file next to it as `data/inventory.db.v9.bak` (the number is the database version you came from).

## Development
```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest -q                              # API + migration tests (uses a temporary data folder)
node --check static/app.js static/settings.js
uvicorn main:app --reload
```
GitHub Actions runs the tests, the JS syntax check and a Docker build on every push/PR.
Interactive API docs are available at `/docs`.

## Project layout
```
main.py          FastAPI app: JSON API + serves the UI
schemas.py       request validation (pydantic)
db.py            SQLite schema, migrations (v1→v11), connection helper, first-run seed data
money.py         dollars <-> cents helpers
csv_import.py      CSV parsing helpers for the importer
VERSION           app version (MAJOR.MINOR.PATCH), see CHANGELOG.md
static/          index.html, style.css, app.js (inventory/item/sales/dashboard), settings.js, manifest + icons
tests/           pytest suite
data/            runtime data (git-ignored)
```

## License
Licensed under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for the copyright notice.
