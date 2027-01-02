"""A v1 database (money as dollars, one sale per item) must upgrade to v2 without losing anything."""
import sqlite3

import db

V1_SCHEMA = """
CREATE TABLE platforms (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, fee_pct REAL NOT NULL DEFAULT 0, fee_fixed REAL NOT NULL DEFAULT 0);
CREATE TABLE lists (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, manual INTEGER NOT NULL DEFAULT 0);
CREATE TABLE list_options (id INTEGER PRIMARY KEY, list_id INTEGER NOT NULL REFERENCES lists(id) ON DELETE CASCADE, value TEXT NOT NULL COLLATE NOCASE, sort INTEGER NOT NULL DEFAULT 0, archived INTEGER NOT NULL DEFAULT 0, last_used TEXT, UNIQUE (list_id, value));
CREATE TABLE categories (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, sort INTEGER NOT NULL DEFAULT 0);
CREATE TABLE category_fields (id INTEGER PRIMARY KEY, category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE, key TEXT NOT NULL, label TEXT NOT NULL, type TEXT NOT NULL, list_id INTEGER REFERENCES lists(id), in_title INTEGER NOT NULL DEFAULT 0, sort INTEGER NOT NULL DEFAULT 0, UNIQUE (category_id, key));
CREATE TABLE items (id INTEGER PRIMARY KEY, title TEXT NOT NULL, category_id INTEGER NOT NULL REFERENCES categories(id), status TEXT NOT NULL DEFAULT 'acquired', condition_id INTEGER REFERENCES list_options(id), cost REAL, asking_price REAL, min_offer REAL, quantity INTEGER NOT NULL DEFAULT 1, serial TEXT, location TEXT, notes TEXT, date_acquired TEXT, specs TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL DEFAULT (datetime('now')), updated_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE photos (id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE, filename TEXT NOT NULL, thumb TEXT NOT NULL, sort INTEGER NOT NULL DEFAULT 0, is_cover INTEGER NOT NULL DEFAULT 0);
CREATE TABLE listings (id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE, platform_id INTEGER NOT NULL REFERENCES platforms(id), url TEXT, price REAL, listed_at TEXT, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE sales (id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL UNIQUE REFERENCES items(id) ON DELETE CASCADE, platform_id INTEGER REFERENCES platforms(id), sold_price REAL NOT NULL, shipping_charged REAL NOT NULL DEFAULT 0, shipping_cost REAL NOT NULL DEFAULT 0, fee_pct REAL NOT NULL DEFAULT 0, fee_fixed REAL NOT NULL DEFAULT 0, fee_amount REAL NOT NULL DEFAULT 0, sold_at TEXT NOT NULL);
INSERT INTO platforms VALUES (1, 'eBay.ca', 13, 0.3);
INSERT INTO categories VALUES (1, 'Laptop', 0);
INSERT INTO items (id, title, category_id, status, cost, asking_price, quantity, date_acquired) VALUES (1, 'Old laptop', 1, 'shipped', 19.99, 250.5, 1, '2026-01-01');
INSERT INTO items (id, title, category_id, status, cost, asking_price, quantity, date_acquired) VALUES (2, 'Old RAM lot', 1, 'sold', 10, 30, 4, '2026-01-01');
INSERT INTO items (id, title, category_id, status, asking_price, quantity, date_acquired) VALUES (3, 'No cost', 1, 'acquired', 100, 1, '2026-01-01');
INSERT INTO listings VALUES (1, 1, 1, 'https://ebay.ca/x', 250.5, '2026-01-02', 1);
INSERT INTO sales VALUES (1, 1, 1, 240, 15.25, 12.1, 13, 0.3, 33.48, '2026-02-01');
INSERT INTO sales VALUES (2, 2, 1, 100, 0, 0, 0, 0, 0, '2026-02-02');
"""


def test_v1_database_upgrades_to_v2(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "inventory.db"))
    monkeypatch.setattr(db, "PHOTO_DIR", str(tmp_path / "photos"))
    raw = sqlite3.connect(db.DB_PATH)
    raw.executescript(V1_SCHEMA)
    raw.commit()
    raw.close()

    db.init_db()

    assert (tmp_path / "inventory.db.v1.bak").exists()                       # old database kept as a backup
    conn = db.connect()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    item = conn.execute("SELECT * FROM items WHERE id=1").fetchone()
    assert (item["cost_cents"], item["asking_cents"]) == (1999, 25050)       # 19.99 -> 1999 (no float drift)
    assert conn.execute("SELECT cost_cents FROM items WHERE id=3").fetchone()[0] is None
    sale = conn.execute("SELECT * FROM sales WHERE item_id=1").fetchone()
    assert (sale["sold_price_cents"], sale["shipping_charged_cents"], sale["shipping_cost_cents"], sale["fee_amount_cents"]) == (24000, 1525, 1210, 3348)
    assert sale["shipped"] == 1 and sale["quantity"] == 1
    lot = conn.execute("SELECT s.* FROM sales s JOIN items i ON i.id = s.item_id WHERE i.title = 'Old RAM lot'").fetchall()
    assert len(lot) == 4 and {x["quantity"] for x in lot} == {1} and not any(x["shipped"] for x in lot)   # the sale covered the whole lot of 4 laptops
    assert sum(x["sold_price_cents"] for x in lot) == 10000
    assert conn.execute("SELECT fee_fixed_cents FROM platforms").fetchone()[0] == 30
    assert conn.execute("SELECT price_cents FROM listings").fetchone()[0] == 25050
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.close()


def test_per_category_fields_become_one_shared_library(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "inventory.db"))
    monkeypatch.setattr(db, "PHOTO_DIR", str(tmp_path / "photos"))
    raw = sqlite3.connect(db.DB_PATH)
    raw.executescript(V1_SCHEMA)
    raw.executescript("""
        INSERT INTO categories VALUES (2, 'RAM', 1);
        INSERT INTO lists VALUES (1, 'Storage size', 0), (2, 'Memory capacity', 0);
        INSERT INTO list_options (id, list_id, value) VALUES (10, 1, '512GB'), (20, 2, '16GB');
        INSERT INTO category_fields (id, category_id, key, label, type, list_id, in_title, sort) VALUES
            (1, 1, 'brand', 'Brand', 'text', NULL, 1, 0),
            (2, 2, 'brand', 'Brand', 'text', NULL, 1, 0),
            (3, 1, 'capacity', 'Capacity', 'dropdown', 1, 1, 1),
            (4, 2, 'capacity', 'Capacity', 'dropdown', 2, 1, 1);
        INSERT INTO items (id, title, category_id, quantity, specs) VALUES
            (10, 'Ram stick', 2, 1, '{"brand": "Kingston", "capacity": 20}');
    """)
    raw.commit()
    raw.close()

    db.init_db()

    conn = db.connect()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    fields = {r["label"]: r for r in conn.execute("SELECT * FROM fields")}
    assert set(fields) == {"Brand", "Capacity", "Capacity (RAM)"}            # identical Brand merged, clashing Capacity kept apart
    assert fields["Capacity (RAM)"]["key"] == "capacity_2"
    brand_links = conn.execute("SELECT COUNT(*) FROM category_fields WHERE field_id=?", (fields["Brand"]["id"],)).fetchone()[0]
    assert brand_links == 2
    import json
    assert json.loads(conn.execute("SELECT specs FROM items WHERE id=10").fetchone()["specs"]) == {"brand": "Kingston", "capacity_2": 20}
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.close()


def test_v3_database_gets_archivable_platforms(tmp_path, monkeypatch):
    """A v3 database upgrades to v4: platforms gain an archived column (everything stays active)."""
    monkeypatch.setattr(db, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "inventory.db"))
    monkeypatch.setattr(db, "PHOTO_DIR", str(tmp_path / "photos"))
    db.init_db()                                                      # fresh current-version database
    raw = sqlite3.connect(db.DB_PATH)
    raw.execute("ALTER TABLE platforms DROP COLUMN archived")         # make it look like v3
    raw.execute("PRAGMA user_version = 3")
    raw.commit()
    raw.close()

    db.init_db()

    assert (tmp_path / "inventory.db.v3.bak").exists()
    conn = db.connect()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    rows = conn.execute("SELECT archived FROM platforms").fetchall()
    assert rows and all(r["archived"] == 0 for r in rows)
    conn.close()


def test_v4_database_gets_settings_table(tmp_path, monkeypatch):
    """A v4 database upgrades to v5: the settings table appears and nothing else changes."""
    monkeypatch.setattr(db, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "inventory.db"))
    monkeypatch.setattr(db, "PHOTO_DIR", str(tmp_path / "photos"))
    db.init_db()
    raw = sqlite3.connect(db.DB_PATH)
    raw.execute("DROP TABLE settings")
    raw.execute("PRAGMA user_version = 4")
    raw.commit()
    platforms_before = raw.execute("SELECT COUNT(*) FROM platforms").fetchone()[0]
    raw.close()

    db.init_db()

    assert (tmp_path / "inventory.db.v4.bak").exists()
    conn = db.connect()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert conn.execute("SELECT COUNT(*) FROM settings WHERE key <> 'next_asset_no'").fetchone()[0] == 0   # no saved preferences yet
    assert conn.execute("SELECT COUNT(*) FROM platforms").fetchone()[0] == platforms_before
    conn.close()


def test_v5_database_gets_asset_tags(tmp_path, monkeypatch):
    """A v5 database upgrades to v6: every existing item gets FL-<id> and the counter continues after the highest id."""
    monkeypatch.setattr(db, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "inventory.db"))
    monkeypatch.setattr(db, "PHOTO_DIR", str(tmp_path / "photos"))
    db.init_db()
    raw = sqlite3.connect(db.DB_PATH)
    cat = raw.execute("SELECT id FROM categories LIMIT 1").fetchone()[0]
    for n in (1, 2, 7):
        raw.execute("INSERT INTO items (id, title, category_id) VALUES (?, ?, ?)", (n, f"Item {n}", cat))
    raw.execute("DROP INDEX idx_items_asset_tag")
    raw.execute("ALTER TABLE items DROP COLUMN asset_tag")                  # make it look like v5
    raw.execute("DELETE FROM settings WHERE key = 'next_asset_no'")
    raw.execute("PRAGMA user_version = 5")
    raw.commit()
    raw.close()

    db.init_db()

    assert (tmp_path / "inventory.db.v5.bak").exists()
    conn = db.connect()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    tags = dict(conn.execute("SELECT id, asset_tag FROM items").fetchall())
    assert tags == {1: "FL-000001", 2: "FL-000002", 7: "FL-000007"}
    assert conn.execute("SELECT value FROM settings WHERE key = 'next_asset_no'").fetchone()[0] == "8"
    conn.close()


def test_v10_database_gets_other_costs_and_keeps_listings(tmp_path, monkeypatch):
    """v11: a new empty "other costs" column; listings that a sale had switched off are "on" again (the item is sold, so they still show as ended)."""
    monkeypatch.setattr(db, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "inventory.db"))
    monkeypatch.setattr(db, "PHOTO_DIR", str(tmp_path / "photos"))
    db.init_db()
    raw = sqlite3.connect(db.DB_PATH)
    raw.execute("ALTER TABLE items DROP COLUMN other_cost_cents")            # make it look like v10
    raw.execute("INSERT INTO items (id, title, category_id, status, cost_cents, asset_tag) VALUES (1, 'Sold', 1, 'sold', 5000, 'FL-1'), (2, 'Ended', 1, 'ready', NULL, 'FL-2')")
    raw.execute("INSERT INTO listings (item_id, platform_id, active) VALUES (1, 1, 0), (2, 1, 0)")
    raw.execute("PRAGMA user_version = 10")
    raw.commit()
    raw.close()

    db.init_db()

    assert (tmp_path / "inventory.db.v10.bak").exists()
    conn = db.connect()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert [tuple(r) for r in conn.execute("SELECT cost_cents, other_cost_cents FROM items ORDER BY id")] == [(5000, None), (None, None)]
    assert [r[0] for r in conn.execute("SELECT active FROM listings ORDER BY item_id")] == [1, 0]
    conn.close()


def test_v11_notes_become_internal_notes(tmp_path, monkeypatch):
    """v12: the old notes stay where they are (internal) and the new listing notes start empty."""
    monkeypatch.setattr(db, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "inventory.db"))
    monkeypatch.setattr(db, "PHOTO_DIR", str(tmp_path / "photos"))
    db.init_db()
    raw = sqlite3.connect(db.DB_PATH)
    raw.execute("ALTER TABLE items DROP COLUMN listing_notes")               # make it look like v11
    raw.execute("INSERT INTO items (id, title, category_id, notes) VALUES (1, 'Old', 1, 'private')")
    raw.execute("PRAGMA user_version = 11")
    raw.commit()
    raw.close()

    db.init_db()

    assert (tmp_path / "inventory.db.v11.bak").exists()
    conn = db.connect()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert tuple(conn.execute("SELECT notes, listing_notes FROM items").fetchone()) == ("private", None)
    conn.close()
