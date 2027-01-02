"""Database layer: SQLite schema, migration, connection helper and first-run seed data.

Kept deliberately simple and linear: plain sqlite3, no ORM.
Schema version is stored in PRAGMA user_version (SCHEMA_VERSION below = current). v2 money in cents + many sales per item, v3 shared field library,
v4 archivable platforms, v5 settings table, v6 asset tags, v7-v9 units inside items, v10 no more units: one laptop = one item,
v11 other costs, v12 listing notes.
"""
import json
import os
import re
import shutil
import sqlite3
from contextlib import contextmanager

# Everything persistent lives under DATA_DIR (mount this as a volume in Docker).
DATA_DIR = os.environ.get("DATA_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))
DB_PATH = os.path.join(DATA_DIR, "inventory.db")
PHOTO_DIR = os.path.join(DATA_DIR, "photos")

SCHEMA_VERSION = 12
STATUSES = ["acquired", "ready", "listed", "sold", "shipped", "removed"]
MANUAL_STATUSES = ["acquired", "ready", "listed", "removed"]   # sold/shipped are set by recording sales
FIELD_TYPES = ["dropdown", "text", "number", "yesno"]

# Tables that never changed between versions.
STATIC_SCHEMA = """
-- A "list" is a set of dropdown options (Brand, CPU, RAM size ...).
-- manual = 1 means options keep a hand-set order (RAM sizes); 0 means natural A-Z.
CREATE TABLE IF NOT EXISTS lists (
    id     INTEGER PRIMARY KEY,
    name   TEXT NOT NULL UNIQUE COLLATE NOCASE,
    manual INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS list_options (
    id        INTEGER PRIMARY KEY,
    list_id   INTEGER NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
    value     TEXT NOT NULL COLLATE NOCASE,
    sort      INTEGER NOT NULL DEFAULT 0,
    archived  INTEGER NOT NULL DEFAULT 0,
    last_used TEXT,
    UNIQUE (list_id, value)
);

CREATE TABLE IF NOT EXISTS categories (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    sort INTEGER NOT NULL DEFAULT 0,
    track_units INTEGER NOT NULL DEFAULT 0    -- 1 = every piece is its own item, so quantity is always 1 (laptops); 0 = one item with a quantity (RAM)
);

-- App-wide preferences (Settings > General). One row per key, value is JSON. Missing key = built-in default (see main.py).
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Copies of an item can share the same photo files, so a file goes only when no row uses it any more (main.py: remove_photo_files).
CREATE TABLE IF NOT EXISTS photos (
    id       INTEGER PRIMARY KEY,
    item_id  INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    thumb    TEXT NOT NULL,
    sort     INTEGER NOT NULL DEFAULT 0,
    is_cover INTEGER NOT NULL DEFAULT 0
);
"""

# Tables that changed in v2. {t} is the table name, so the migration can build "<name>_new" copies.
# All money columns are integer cents.
TABLES = {
    "platforms": """
        CREATE TABLE IF NOT EXISTS {t} (
            id              INTEGER PRIMARY KEY,
            name            TEXT NOT NULL UNIQUE COLLATE NOCASE,
            fee_pct         REAL NOT NULL DEFAULT 0,        -- percent of (sold price + shipping charged)
            fee_fixed_cents INTEGER NOT NULL DEFAULT 0,     -- flat fee per sale
            archived        INTEGER NOT NULL DEFAULT 0      -- 1 = hidden from the pickers, old listings/sales keep the name
        )""",
    "items": """
        CREATE TABLE IF NOT EXISTS {t} (
            id              INTEGER PRIMARY KEY,
            asset_tag       TEXT,           -- FL-000042: unique, never reused, what you search for (unique index in create_schema)
            title           TEXT NOT NULL,
            category_id     INTEGER NOT NULL REFERENCES categories(id),
            status          TEXT NOT NULL DEFAULT 'acquired',
            condition_id    INTEGER REFERENCES list_options(id),
            cost_cents      INTEGER,        -- paid, per unit
            other_cost_cents INTEGER,       -- parts, repairs, shipping to you: per unit, on top of cost_cents
            asking_cents    INTEGER,        -- per unit
            min_offer_cents INTEGER,        -- per unit
            quantity        INTEGER NOT NULL DEFAULT 1,   -- pieces acquired (remaining = quantity - pieces sold); always 1 when the category has track_units
            serial          TEXT,
            location        TEXT,
            notes           TEXT,           -- internal notes: never part of the listing text
            listing_notes   TEXT,           -- for the buyer: copied with the listing text
            date_acquired   TEXT,
            specs           TEXT NOT NULL DEFAULT '{{}}', -- JSON {{field key: value}}; dropdowns store option ids
            created_at      TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
        )""",
    "listings": """
        CREATE TABLE IF NOT EXISTS {t} (
            id          INTEGER PRIMARY KEY,
            item_id     INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
            platform_id INTEGER NOT NULL REFERENCES platforms(id),
            url         TEXT,
            price_cents INTEGER,
            listed_at   TEXT,
            active      INTEGER NOT NULL DEFAULT 1
        )""",
    # The field library: every field is defined once and can be used by any number of categories (like columns in a sheet).
    "fields": """
        CREATE TABLE IF NOT EXISTS {t} (
            id      INTEGER PRIMARY KEY,
            key     TEXT NOT NULL UNIQUE,
            label   TEXT NOT NULL UNIQUE COLLATE NOCASE,
            type    TEXT NOT NULL,
            list_id INTEGER REFERENCES lists(id)
        )""",
    "category_fields": """
        CREATE TABLE IF NOT EXISTS {t} (
            category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
            field_id    INTEGER NOT NULL REFERENCES fields(id) ON DELETE CASCADE,
            in_title    INTEGER NOT NULL DEFAULT 0,
            sort        INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (category_id, field_id)
        )""",
    # One row per sale. An item can have several (selling 10 RAM sticks in 3 orders).
    "sales": """
        CREATE TABLE IF NOT EXISTS {t} (
            id                     INTEGER PRIMARY KEY,
            item_id                INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
            platform_id            INTEGER REFERENCES platforms(id),
            quantity               INTEGER NOT NULL DEFAULT 1,
            sold_price_cents       INTEGER NOT NULL,                -- total received for these units
            shipping_charged_cents INTEGER NOT NULL DEFAULT 0,      -- what the buyer paid you for shipping
            shipping_cost_cents    INTEGER NOT NULL DEFAULT 0,      -- what the label actually cost you
            fee_pct                REAL NOT NULL DEFAULT 0,
            fee_fixed_cents        INTEGER NOT NULL DEFAULT 0,
            fee_amount_cents       INTEGER NOT NULL DEFAULT 0,      -- final fee (calculated, or overridden)
            sold_at                TEXT NOT NULL,
            shipped                INTEGER NOT NULL DEFAULT 0
        )""",
}

# ---------------------------------------------------------------- seed data
# Platform fee defaults are PLACEHOLDERS - edit them in Settings to your real rates.
PLATFORMS = [("eBay.ca", 13.0, 30), ("Facebook Marketplace", 0.0, 0), ("Other", 0.0, 0)]   # fixed fee in cents

# name -> (manual order?, options)
LISTS = {
    "Brand": (0, ["Acer", "ADATA", "Apple", "ASUS", "Cisco", "Crucial", "Dell", "HP", "Kingston", "Lenovo",
                  "Logitech", "Meraki", "Microsoft", "Samsung", "Seagate", "SK Hynix", "Ubiquiti",
                  "Western Digital"]),
    "Condition": (1, ["New in box", "Open box", "Like new", "Good", "Fair", "For parts"]),
    "CPU": (0, ["Intel Core i3", "Intel Core i5", "Intel Core i7", "Intel Core i9", "Intel Core Ultra 5",
                "Intel Core Ultra 7", "Intel Celeron", "Intel Pentium", "AMD Ryzen 3", "AMD Ryzen 5",
                "AMD Ryzen 7", "AMD Ryzen 9", "Apple M1", "Apple M2", "Apple M3", "Apple M3 Pro"]),
    "RAM size": (1, ["4GB", "8GB", "16GB", "32GB", "64GB", "128GB"]),
    "Storage type": (0, ["eMMC", "HDD", "NVMe SSD", "SATA SSD"]),
    "Storage size": (1, ["128GB", "256GB", "512GB", "1TB", "2TB", "4TB"]),
    "Screen size": (1, ['13"', '14"', '15.6"', '17"', '21.5"', '24"', '27"', '32"']),
    "Resolution": (1, ["1366x768", "1920x1080", "1920x1200", "2560x1440", "3840x2160", "5120x2880"]),
    "GPU": (0, ["Integrated", "NVIDIA GeForce", "NVIDIA Quadro", "AMD Radeon"]),
    "OS": (0, ["No OS", "Windows 10 Pro", "Windows 11 Home", "Windows 11 Pro", "macOS", "Linux"]),
    "Keyboard layout": (0, ["US", "CA bilingual", "CA French", "UK"]),
    "Cosmetic grade": (1, ["A", "B", "C"]),
    "Memory type": (1, ["DDR3", "DDR4", "DDR5"]),
    "Form factor": (0, ["DIMM", "SODIMM"]),
    "Memory capacity": (1, ["2GB", "4GB", "8GB", "16GB", "32GB", "64GB"]),
    "Memory speed": (1, ["2666MHz", "3200MHz", "4800MHz", "5200MHz", "5600MHz"]),
    "Network device type": (0, ["Access point", "Antenna", "Firewall", "Router", "Switch", "Other"]),
    "Switch ports": (1, ["5", "8", "16", "24", "48"]),
    "PoE": (1, ["None", "PoE", "PoE+", "PoE++"]),
    "Panel type": (0, ["IPS", "OLED", "TN", "VA"]),
    "Refresh rate": (1, ["60Hz", "75Hz", "120Hz", "144Hz", "165Hz"]),
    "Drive interface": (0, ["M.2 NVMe", "M.2 SATA", "SATA", "SAS", "USB"]),
    "Accessory type": (0, ["Bag", "Cable", "Charger", "Dock", "Headset", "Keyboard", "Mouse", "Webcam", "Other"]),
}

# category -> fields: (label, type, list name, used in auto title)
CATEGORIES = {
    "Laptop": [
        ("Brand", "dropdown", "Brand", 1), ("Model", "text", None, 1), ("CPU", "dropdown", "CPU", 1),
        ("CPU model", "text", None, 1),
        ("RAM", "dropdown", "RAM size", 1), ("Storage type", "dropdown", "Storage type", 0),
        ("Storage", "dropdown", "Storage size", 1), ("Screen size", "dropdown", "Screen size", 0),
        ("Resolution", "dropdown", "Resolution", 0), ("GPU", "dropdown", "GPU", 0),
        ("Battery health %", "number", None, 0), ("OS", "dropdown", "OS", 0),
        ("Charger included", "yesno", None, 0), ("Keyboard layout", "dropdown", "Keyboard layout", 0),
        ("Cosmetic grade", "dropdown", "Cosmetic grade", 0),
    ],
    "Desktop / Mini PC": [
        ("Brand", "dropdown", "Brand", 1), ("Model", "text", None, 1), ("CPU", "dropdown", "CPU", 1),
        ("CPU model", "text", None, 1),
        ("RAM", "dropdown", "RAM size", 1), ("Storage type", "dropdown", "Storage type", 0),
        ("Storage", "dropdown", "Storage size", 1), ("GPU", "dropdown", "GPU", 0),
        ("OS", "dropdown", "OS", 0), ("Power adapter included", "yesno", None, 0),
        ("Peripherals included", "text", None, 0), ("Cosmetic grade", "dropdown", "Cosmetic grade", 0),
    ],
    "RAM": [
        ("Brand", "dropdown", "Brand", 1), ("Memory type", "dropdown", "Memory type", 1),
        ("Form factor", "dropdown", "Form factor", 1), ("Module capacity", "dropdown", "Memory capacity", 1),
        ("Speed", "dropdown", "Memory speed", 1), ("ECC", "yesno", None, 0), ("Part number", "text", None, 0),
    ],
    "Networking": [
        ("Brand", "dropdown", "Brand", 1), ("Model", "text", None, 1),
        ("Device type", "dropdown", "Network device type", 0), ("Ports", "dropdown", "Switch ports", 0),
        ("PoE", "dropdown", "PoE", 0), ("Claimed in dashboard", "yesno", None, 0),
        ("Power cord included", "yesno", None, 0),
    ],
    "Monitor": [
        ("Brand", "dropdown", "Brand", 1), ("Model", "text", None, 1), ("Screen size", "dropdown", "Screen size", 1),
        ("Resolution", "dropdown", "Resolution", 1), ("Panel type", "dropdown", "Panel type", 0),
        ("Refresh rate", "dropdown", "Refresh rate", 0), ("Stand included", "yesno", None, 0),
    ],
    "Storage": [
        ("Brand", "dropdown", "Brand", 1), ("Model", "text", None, 1), ("Storage type", "dropdown", "Storage type", 1),
        ("Capacity", "dropdown", "Storage size", 1), ("Interface", "dropdown", "Drive interface", 0),
        ("Health / power-on hours", "text", None, 0),
    ],
    "Accessory": [
        ("Type", "dropdown", "Accessory type", 1), ("Brand", "dropdown", "Brand", 1), ("Model", "text", None, 1),
        ("Compatibility", "text", None, 0),
    ],
}


def slug(text):
    """Stable key for a field label: 'Battery health %' -> 'battery_health'."""
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return s or "field"


def connect():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")      # readers don't block the writer
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA busy_timeout = 5000")     # wait up to 5s instead of failing with "database is locked"
    return conn


@contextmanager
def session(write=False):
    """One connection per request: commit on success, roll back on error.
    write=True takes the write lock first. Every request that changes something needs it: what it reads (how many are left, the next asset tag)
    then still holds when it writes. Without it, two sales at the same moment could both take the last piece."""
    conn = connect()
    try:
        if write:
            conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------- init + migration
def init_db():
    os.makedirs(PHOTO_DIR, exist_ok=True)
    raw = sqlite3.connect(DB_PATH)
    try:
        version = raw.execute("PRAGMA user_version").fetchone()[0]
        has_items = raw.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='items'").fetchone()
        if has_items and version < SCHEMA_VERSION:
            raw.close()
            shutil.copy2(DB_PATH, f"{DB_PATH}.v{max(version, 1)}.bak")
            raw = sqlite3.connect(DB_PATH)
            if version < 2:
                migrate_v1_to_v2(raw)
            if version < 3:
                migrate_v2_to_v3(raw)
            if version < 4:
                migrate_v3_to_v4(raw)
            if version < 5:
                migrate_v4_to_v5(raw)
            if version < 6:
                migrate_v5_to_v6(raw)
            if version < 7:
                migrate_v6_to_v7(raw)
            if version < 8:
                migrate_v7_to_v8(raw)
            if version < 9:
                migrate_v8_to_v9(raw)
            if version < 10:
                migrate_v9_to_v10(raw)
            if version < 11:
                migrate_v10_to_v11(raw)
            if version < 12:
                migrate_v11_to_v12(raw)
    finally:
        raw.close()

    with session() as conn:
        create_schema(conn)
        if conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0] == 0:
            seed(conn)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def create_schema(conn):
    conn.executescript(STATIC_SCHEMA)
    for name, ddl in TABLES.items():
        conn.execute(ddl.format(t=name))
    # asset tags are unique (ignoring case); items without one yet (NULL) do not clash
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_items_asset_tag ON items(asset_tag COLLATE NOCASE)")


V2_TABLES = ("platforms", "items", "listings", "sales")


def migrate_v1_to_v2(conn):
    """v1 stored money as REAL dollars and allowed one sale per item (the whole lot).
    v2 stores integer cents and many sales per item. Standard SQLite recipe: build new tables, copy, swap."""
    conn.isolation_level = None                       # we control the transaction ourselves
    conn.execute("PRAGMA foreign_keys = OFF")          # must be set outside a transaction
    cents = lambda col: f"CASE WHEN {col} IS NULL THEN NULL ELSE CAST(ROUND({col} * 100) AS INTEGER) END"
    conn.execute("BEGIN")
    try:
        for name in V2_TABLES:
            conn.execute(TABLES[name].format(t=name + "_new").replace("IF NOT EXISTS ", ""))
        conn.execute(f"""INSERT INTO platforms_new (id, name, fee_pct, fee_fixed_cents)
                         SELECT id, name, fee_pct, COALESCE({cents('fee_fixed')}, 0) FROM platforms""")
        conn.execute(f"""INSERT INTO items_new (id, title, category_id, status, condition_id, cost_cents, asking_cents,
                             min_offer_cents, quantity, serial, location, notes, date_acquired, specs, created_at, updated_at)
                         SELECT id, title, category_id, status, condition_id, {cents('cost')}, {cents('asking_price')},
                             {cents('min_offer')}, quantity, serial, location, notes, date_acquired, specs, created_at, updated_at
                         FROM items""")
        conn.execute(f"""INSERT INTO listings_new (id, item_id, platform_id, url, price_cents, listed_at, active)
                         SELECT id, item_id, platform_id, url, {cents('price')}, listed_at, active FROM listings""")
        # old sales covered the whole lot: quantity = the item's quantity; "shipped" came from the item status
        conn.execute(f"""INSERT INTO sales_new (id, item_id, platform_id, quantity, sold_price_cents, shipping_charged_cents,
                             shipping_cost_cents, fee_pct, fee_fixed_cents, fee_amount_cents, sold_at, shipped)
                         SELECT s.id, s.item_id, s.platform_id, i.quantity, COALESCE({cents('s.sold_price')}, 0),
                             COALESCE({cents('s.shipping_charged')}, 0), COALESCE({cents('s.shipping_cost')}, 0), s.fee_pct,
                             COALESCE({cents('s.fee_fixed')}, 0), COALESCE({cents('s.fee_amount')}, 0), s.sold_at,
                             CASE WHEN i.status = 'shipped' THEN 1 ELSE 0 END
                         FROM sales s JOIN items i ON i.id = s.item_id""")
        for name in ("sales", "listings", "items", "platforms"):
            conn.execute(f"DROP TABLE {name}")
        for name in ("platforms", "items", "listings", "sales"):
            conn.execute(f"ALTER TABLE {name}_new RENAME TO {name}")
        conn.execute("PRAGMA user_version = 2")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    conn.execute("PRAGMA foreign_keys = ON")
    bad = conn.execute("PRAGMA foreign_key_check").fetchall()
    if bad:
        raise RuntimeError(f"Migration left broken references: {bad[:3]}")


def migrate_v2_to_v3(conn):
    """v2 defined fields inside every category. v3 has one shared library that categories pick from.
    Identical fields (same key, label, type, list) merge; clashes stay apart with the category name added to the label."""
    conn.row_factory = sqlite3.Row
    conn.isolation_level = None
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("BEGIN")
    try:
        old = [dict(r) for r in conn.execute(
            "SELECT cf.*, c.name AS cat_name FROM category_fields cf JOIN categories c ON c.id = cf.category_id "
            "ORDER BY c.sort, c.id, cf.sort, cf.id")]
        conn.execute(TABLES["fields"].format(t="fields").replace("IF NOT EXISTS ", ""))
        conn.execute(TABLES["category_fields"].format(t="category_fields_new").replace("IF NOT EXISTS ", ""))
        by_sig, key_of, used_keys, used_labels, renamed = {}, {}, set(), set(), {}
        for r in old:
            sig = (r["key"], r["label"], r["type"], r["list_id"])
            if sig not in by_sig:
                key, n = r["key"], 2
                while key in used_keys:
                    key, n = f"{r['key']}_{n}", n + 1
                label, n = r["label"], 2
                if label.lower() in used_labels:
                    label = f"{r['label']} ({r['cat_name']})"
                    while label.lower() in used_labels:
                        label, n = f"{r['label']} ({r['cat_name']} {n})", n + 1
                fid = conn.execute("INSERT INTO fields (key, label, type, list_id) VALUES (?,?,?,?)",
                                   (key, label, r["type"], r["list_id"])).lastrowid
                by_sig[sig], key_of[fid] = fid, key
                used_keys.add(key)
                used_labels.add(label.lower())
            fid = by_sig[sig]
            if key_of[fid] != r["key"]:
                renamed[(r["category_id"], r["key"])] = key_of[fid]
            conn.execute("INSERT INTO category_fields_new (category_id, field_id, in_title, sort) VALUES (?,?,?,?)",
                         (r["category_id"], fid, r["in_title"], r["sort"]))
        if renamed:
            for item in [dict(i) for i in conn.execute("SELECT id, category_id, specs FROM items")]:
                specs = json.loads(item["specs"] or "{}")
                hit = {k for k in specs if (item["category_id"], k) in renamed}
                if hit:
                    new = {renamed[(item["category_id"], k)] if k in hit else k: v for k, v in specs.items()}
                    conn.execute("UPDATE items SET specs=? WHERE id=?", (json.dumps(new), item["id"]))
        conn.execute("DROP TABLE category_fields")
        conn.execute("ALTER TABLE category_fields_new RENAME TO category_fields")
        conn.execute("PRAGMA user_version = 3")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    conn.execute("PRAGMA foreign_keys = ON")
    bad = conn.execute("PRAGMA foreign_key_check").fetchall()
    if bad:
        raise RuntimeError(f"Migration left broken references: {bad[:3]}")


def migrate_v3_to_v4(conn):
    """v4 lets a platform be archived instead of deleted (one new column, existing rows stay active)."""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(platforms)")]
    if "archived" not in cols:                          # a v1 -> v4 upgrade already built the table with it
        conn.execute("ALTER TABLE platforms ADD COLUMN archived INTEGER NOT NULL DEFAULT 0")
    conn.execute("PRAGMA user_version = 4")
    conn.commit()


def migrate_v4_to_v5(conn):
    """v5 adds the settings table (defaults for new items/sales, currency, stale threshold). No existing data changes."""
    conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("PRAGMA user_version = 5")
    conn.commit()


def migrate_v5_to_v6(conn):
    """v6 gives every item an asset tag like FL-000042 (built from its id, so existing items keep a stable number).
    The next number to hand out is saved in settings, so a tag is never reused after an item is deleted."""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(items)")]
    if "asset_tag" not in cols:
        conn.execute("ALTER TABLE items ADD COLUMN asset_tag TEXT")
    conn.execute("UPDATE items SET asset_tag = printf('FL-%06d', id) WHERE asset_tag IS NULL")
    top = conn.execute("SELECT COALESCE(MAX(id), 0) FROM items").fetchone()[0]
    conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('next_asset_no', ?)", (str(top + 1),))
    conn.execute("PRAGMA user_version = 6")
    conn.commit()


def next_asset_tag(conn):
    """The next free tag, FL-000001, FL-000002 ... Numbers are never reused, even after an item is deleted."""
    saved = conn.execute("SELECT value FROM settings WHERE key='next_asset_no'").fetchone()
    top = conn.execute("SELECT MAX(CAST(SUBSTR(asset_tag, 4) AS INTEGER)) FROM items WHERE asset_tag LIKE 'FL-%'").fetchone()[0] or 0
    number = max(int(json.loads(saved[0])) if saved else 1, top + 1)      # also steps past tags that were typed or imported
    conn.execute("INSERT INTO settings (key, value) VALUES ('next_asset_no', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                 (json.dumps(number + 1),))
    return f"FL-{number:06d}"


def migrate_v6_to_v7(conn):
    """v7 adds the units table: every item gets one unit per `quantity`. The first unit keeps the item's tag and serial,
    the others get new tags. Serials typed one per line are spread over the units. Existing sales are matched to units in order."""
    conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("""CREATE TABLE IF NOT EXISTS units (
        id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
        asset_tag TEXT NOT NULL, serial TEXT, sale_id INTEGER REFERENCES sales(id) ON DELETE SET NULL)""")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_units_asset_tag ON units(asset_tag COLLATE NOCASE)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_units_item ON units(item_id)")
    if conn.execute("SELECT COUNT(*) FROM units").fetchone()[0] == 0:
        for item_id, tag, quantity, serial in conn.execute("SELECT id, asset_tag, quantity, serial FROM items ORDER BY id").fetchall():
            lines = [x.strip() for x in (serial or "").split("\n")]
            unit_ids = []
            for n in range(max(quantity, 1)):
                unit_tag = tag if n == 0 and tag else next_asset_tag(conn)
                cur = conn.execute("INSERT INTO units (item_id, asset_tag, serial) VALUES (?,?,?)",
                                   (item_id, unit_tag, (lines[n] if n < len(lines) else "") or None))
                unit_ids.append(cur.lastrowid)
            sales = conn.execute("SELECT id, quantity FROM sales WHERE item_id=? ORDER BY id", (item_id,)).fetchall()
            for sale_id, qty in sales:
                for _ in range(qty):
                    if unit_ids:
                        conn.execute("UPDATE units SET sale_id=? WHERE id=?", (sale_id, unit_ids.pop(0)))
    conn.execute("PRAGMA user_version = 7")
    conn.commit()


def migrate_v8_to_v9(conn):
    """v9: units can override the item's specs (units.specs, JSON of only the fields that differ). Existing units override nothing."""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(units)")]
    if "specs" not in cols:
        conn.execute("ALTER TABLE units ADD COLUMN specs TEXT NOT NULL DEFAULT '{}'")
    conn.execute("PRAGMA user_version = 9")
    conn.commit()


TRACKED_CATEGORIES = ("Laptop", "Desktop / Mini PC")     # categories where every piece is its own item by default


def migrate_v7_to_v8(conn):
    """v8: categories get `track_units`. Laptops and desktops track each unit; everything else is a plain quantity,
    so those items keep ONE unit (one tag) however many pieces they have. Extra units from v7 are removed."""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(categories)")]
    if "track_units" not in cols:
        conn.execute("ALTER TABLE categories ADD COLUMN track_units INTEGER NOT NULL DEFAULT 0")
    # match by name so renamed categories ("Desktops", "Mini PCs") are still found
    conn.execute("""UPDATE categories SET track_units = 1 WHERE lower(name) LIKE '%laptop%' OR lower(name) LIKE '%desktop%'
                    OR lower(name) LIKE '%mini pc%' OR lower(name) LIKE '%computer%'""")
    conn.execute("""UPDATE units SET sale_id = NULL WHERE item_id IN
                    (SELECT i.id FROM items i JOIN categories c ON c.id = i.category_id WHERE c.track_units = 0)""")
    conn.execute("""DELETE FROM units WHERE item_id IN (SELECT i.id FROM items i JOIN categories c ON c.id = i.category_id WHERE c.track_units = 0)
                    AND id NOT IN (SELECT MIN(id) FROM units GROUP BY item_id)""")
    conn.execute("""UPDATE items SET asset_tag = (SELECT asset_tag FROM units WHERE item_id = items.id ORDER BY id LIMIT 1)
                    WHERE EXISTS (SELECT 1 FROM units WHERE item_id = items.id)""")
    conn.execute("PRAGMA user_version = 8")
    conn.commit()


def share(total, parts, n):
    """Part n (0, 1, ...) of an amount in cents split over `parts` pieces. The parts always add up to the total again."""
    return total // parts + (1 if n < total % parts else 0)


def migrate_v9_to_v10(conn):
    """v10: one laptop = one item. Until now an item could hold several units, each with its own tag, serial and a few own specs.
    The first unit stays on its item; every other unit becomes an item of its own, with a copy of the shared details, listings and
    photo rows (the photo files are shared). Tags and serials do not change, so printed labels keep working.
    A sale of several laptops becomes one sale per laptop; the amounts are split and still add up. Items with a plain quantity stay whole."""
    conn.isolation_level = None                       # we control the transaction ourselves: all of it, or nothing
    conn.row_factory = sqlite3.Row
    get = lambda sql, *args: [dict(r) for r in conn.execute(sql, args).fetchall()]

    def insert(table, row):
        row = {k: v for k, v in row.items() if k != "id"}
        return conn.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values())).lastrowid

    conn.execute("BEGIN")
    try:
        tracked = {c["id"] for c in get("SELECT id FROM categories WHERE track_units = 1")}
        for item in get("SELECT * FROM items ORDER BY id"):
            units = get("SELECT * FROM units WHERE item_id = ? ORDER BY id", item["id"])
            listings, photos = (get(f"SELECT * FROM {t} WHERE item_id = ? ORDER BY id", item["id"]) for t in ("listings", "photos"))
            sales = {x["id"]: x for x in get("SELECT * FROM sales WHERE item_id = ?", item["id"])}
            split = item["category_id"] in tracked
            for n, unit in enumerate(units):
                specs = {**json.loads(item["specs"] or "{}"), **json.loads(unit["specs"] or "{}")}      # its own values win
                row = dict(item, asset_tag=unit["asset_tag"], serial=unit["serial"],
                           specs=json.dumps({k: v for k, v in specs.items() if v is not None}))         # None = blank on this unit
                sale = sales.get(unit["sale_id"])
                if split:
                    row["quantity"] = 1
                    if sale:
                        row["status"] = "shipped" if sale["shipped"] else "sold"
                if n == 0:
                    item_id = item["id"]
                    conn.execute(f"UPDATE items SET {', '.join(k + ' = ?' for k in row)} WHERE id = ?", list(row.values()) + [item_id])
                else:
                    item_id = insert("items", row)
                    for x in listings:
                        insert("listings", dict(x, item_id=item_id))
                    for x in photos:
                        insert("photos", dict(x, item_id=item_id))
                if split and sale:
                    conn.execute("UPDATE listings SET active = 0 WHERE item_id = ?", (item_id,))
                    pieces = [u["id"] for u in units if u["sale_id"] == sale["id"]]
                    nth = pieces.index(unit["id"])
                    part = dict(sale, item_id=item_id, quantity=1)
                    for col in ("sold_price_cents", "shipping_charged_cents", "shipping_cost_cents", "fee_fixed_cents", "fee_amount_cents"):
                        part[col] = share(sale[col], len(pieces), nth)
                    if nth == 0:                      # the first laptop keeps the original sale row
                        conn.execute(f"UPDATE sales SET {', '.join(k + ' = ?' for k in part)} WHERE id = ?", list(part.values()) + [sale["id"]])
                    else:
                        insert("sales", part)
        conn.execute("DROP TABLE units")
        conn.execute("PRAGMA user_version = 10")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def migrate_v10_to_v11(conn):
    """v11 adds "other costs" (parts, repairs, shipping to you). It also changes what listings.active means: before, a sale switched off
    all listings of the item. Now it only holds what you chose yourself (see load_items), so those are switched on again here."""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(items)")]
    if "other_cost_cents" not in cols:                  # an upgrade from v1 already built the table with it
        conn.execute("ALTER TABLE items ADD COLUMN other_cost_cents INTEGER")
    conn.execute("UPDATE listings SET active = 1 WHERE item_id IN (SELECT id FROM items WHERE status IN ('sold', 'shipped'))")
    conn.execute("PRAGMA user_version = 11")
    conn.commit()


def migrate_v11_to_v12(conn):
    """v12 splits the notes in two. What was written so far stays in `notes` (internal), so nothing private ends up in a listing."""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(items)")]
    if "listing_notes" not in cols:                     # an upgrade from v1 already built the table with it
        conn.execute("ALTER TABLE items ADD COLUMN listing_notes TEXT")
    conn.execute("PRAGMA user_version = 12")
    conn.commit()


def seed(conn):
    for name, pct, fixed_cents in PLATFORMS:
        conn.execute("INSERT INTO platforms (name, fee_pct, fee_fixed_cents) VALUES (?,?,?)", (name, pct, fixed_cents))
    list_ids = {}
    for name, (manual, options) in LISTS.items():
        cur = conn.execute("INSERT INTO lists (name, manual) VALUES (?,?)", (name, manual))
        list_ids[name] = cur.lastrowid
        for n, value in enumerate(options):
            conn.execute("INSERT INTO list_options (list_id, value, sort) VALUES (?,?,?)", (cur.lastrowid, value, n))
    field_ids = {}
    for cat_sort, (cat, fields) in enumerate(CATEGORIES.items()):
        cat_id = conn.execute("INSERT INTO categories (name, sort, track_units) VALUES (?,?,?)",
                              (cat, cat_sort, 1 if cat in TRACKED_CATEGORIES else 0)).lastrowid
        for n, (label, ftype, list_name, in_title) in enumerate(fields):
            if label not in field_ids:
                field_ids[label] = conn.execute("INSERT INTO fields (key, label, type, list_id) VALUES (?,?,?,?)",
                                                (slug(label), label, ftype, list_ids.get(list_name))).lastrowid
            conn.execute("INSERT INTO category_fields (category_id, field_id, in_title, sort) VALUES (?,?,?,?)",
                         (cat_id, field_ids[label], in_title, n))
