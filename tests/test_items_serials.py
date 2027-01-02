"""One laptop = one entry: own tag, serial, price, specs and sale. Also how databases with several units per item are converted (v10)."""
import json
import sqlite3

import db


def _category(client, name, own_entry):
    return client.post("/api/categories", json={"name": name, "track_units": own_entry}).json()["id"]


def _options(client, laptop, label, *values):
    """The field's key and the ids of these choices, e.g. RAM: "16GB", "32GB"."""
    field = next(f for f in laptop["fields"] if f["label"] == label)
    options = next(x for x in client.get("/api/meta").json()["lists"] if x["id"] == field["list_id"])["options"]
    return (field["key"], *(next(o["id"] for o in options if o["value"] == v) for v in values))


def _get(client, item_id):
    return client.get(f"/api/items/{item_id}").json()


# ---------------------------------------------------------------- the quantity rule
def test_a_laptop_is_always_one_piece_and_ram_has_a_quantity(client, laptop, ram, make_item):
    item = make_item(serial="  SN-1 ")
    assert (item["serial"], item["quantity"]) == ("SN-1", 1) and "units" not in item
    r = client.post("/api/items", json={"title": "Two", "category_id": laptop["id"], "quantity": 2})
    assert r.status_code == 400 and "Add more like this" in r.json()["detail"]
    assert client.patch(f"/api/items/{item['id']}", json={"quantity": 2}).status_code == 400
    lot = make_item(category_id=ram["id"], quantity=50)
    sold = client.post(f"/api/items/{lot['id']}/sales", json={"quantity": 10, "sold_price": 100}).json()
    assert sold["remaining"] == 40 and client.patch(f"/api/items/{lot['id']}", json={"quantity": 60}).json()["remaining"] == 50


def test_a_quantity_item_cannot_become_a_laptop_until_its_quantity_is_one(client, laptop, make_item):
    lot = make_item(quantity=3)
    assert client.patch(f"/api/items/{lot['id']}", json={"category_id": laptop["id"]}).status_code == 400
    moved = client.patch(f"/api/items/{lot['id']}", json={"category_id": laptop["id"], "quantity": 1})
    assert moved.status_code == 200 and moved.json()["quantity"] == 1


def test_switching_a_category_never_loses_anything(client):
    cat = _category(client, "Switch test", False)
    lot = client.post("/api/items", json={"title": "Trays", "category_id": cat, "quantity": 3, "serial": "KEEP"}).json()
    r = client.patch(f"/api/categories/{cat}", json={"track_units": True, "name": "Renamed"})
    assert r.status_code == 409 and "Trays" in r.json()["detail"]
    assert _get(client, lot["id"])["category"] == "Switch test"                          # refused = nothing changed at all
    client.patch(f"/api/items/{lot['id']}", json={"quantity": 1})
    for on in (True, False):
        assert client.patch(f"/api/categories/{cat}", json={"track_units": on}).status_code == 200
        now = _get(client, lot["id"])
        assert (now["serial"], now["asset_tag"]) == ("KEEP", lot["asset_tag"])


# ---------------------------------------------------------------- "Add more like this"
def test_copies_share_the_details_but_have_their_own_tag_and_serial(client, laptop, make_item):
    key, gb16 = _options(client, laptop, "RAM", "16GB")
    src = make_item(title="Copy me", serial="CP-0", specs={key: gb16}, status="ready", location="Shelf 2", notes="clean", listing_notes="for buyers", cost=100)
    r = client.post(f"/api/items/{src['id']}/copies", json={"serials": ["CP-1", " CP-2 ", ""], "cost": 90, "date_acquired": "2026-12-01"})
    assert r.status_code == 200, r.text
    made = [_get(client, i) for i in r.json()["ids"]]
    assert [i["serial"] for i in made] == ["CP-1", "CP-2", ""] and len({i["asset_tag"] for i in [src, *made]}) == 4
    for i in made:
        assert (i["title"], i["specs"], i["status"], i["location"], i["notes"], i["listing_notes"], i["asking_price"]) == ("Copy me", src["specs"], "ready", "Shelf 2", "clean", "for buyers", 200)
        assert (i["cost"], i["date_acquired"], i["quantity"], i["sales"], i["listings"]) == (90, "2026-12-01", 1, [], [])
    client.patch(f"/api/items/{made[0]['id']}", json={"asking_price": 150})              # each one stands on its own afterwards
    assert _get(client, src["id"])["asking_price"] == 200


def test_copies_of_a_sold_laptop_are_in_stock(client, make_item):
    src = make_item(serial="SOLD-1")
    client.post(f"/api/items/{src['id']}/sales", json={"quantity": 1, "sold_price": 100, "shipped": True})
    new = client.post(f"/api/items/{src['id']}/copies", json={"serials": ["FRESH-1"]}).json()["ids"][0]
    assert _get(client, new)["status"] == "acquired" and _get(client, new)["remaining"] == 1


def test_copies_refuse_a_serial_that_is_there_already(client, make_item):
    src = make_item(serial="Dupe-9")
    before = len(client.get("/api/items").json())
    url = f"/api/items/{src['id']}/copies"
    twice = client.post(url, json={"serials": ["Nw-1", "nW-1"]})
    assert twice.status_code == 400 and "Nw-1 is in the list twice" in twice.json()["detail"]
    there = client.post(url, json={"serials": ["OK-1", "dupe-9"]})
    assert there.status_code == 409 and src["asset_tag"] in there.json()["detail"]
    assert client.post(url, json={"serials": []}).status_code == 422
    assert client.post(f"/api/items/{make_item(quantity=5)['id']}/copies", json={"serials": ["x"]}).status_code == 400
    assert len(client.get("/api/items").json()) == before + 1                            # only the RAM item made for this test


def _photo(client, item_id):
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), "navy").save(buf, "PNG")
    r = client.post(f"/api/items/{item_id}/photos", files={"files": ("a.png", buf.getvalue(), "image/png")})
    assert r.status_code == 200, r.text
    return _get(client, item_id)["photos"][0]


def test_a_shared_photo_stays_until_the_last_item_lets_go(client, make_item):
    src = make_item(serial="PH-0")
    photo = _photo(client, src["id"])
    a, b = client.post(f"/api/items/{src['id']}/copies", json={"serials": ["PH-1", "PH-2"]}).json()["ids"]
    bare = client.post(f"/api/items/{src['id']}/copies", json={"serials": ["PH-3"], "photos": False}).json()["ids"][0]
    assert _get(client, bare)["photos"] == [] and _get(client, a)["photos"][0]["filename"] == photo["filename"]
    there = lambda: client.get(f"/photos/{photo['filename']}").status_code == 200 and client.get(f"/photos/{photo['thumb']}").status_code == 200
    assert client.delete(f"/api/photos/{photo['id']}").status_code == 200 and there()    # removed from the first item only
    assert client.delete(f"/api/items/{a}").status_code == 200 and there()
    assert client.delete(f"/api/items/{b}").status_code == 200 and not there()           # nobody shows it any more


# ---------------------------------------------------------------- change several at once
def test_bulk_changes_only_the_given_fields(client, make_item):
    a, b = make_item(serial="B-1", location="Old"), make_item(serial="B-2", cost=55)
    r = client.post("/api/items/bulk", json={"ids": [a["id"], b["id"], a["id"]], "asking_price": 175.5, "status": "listed"})
    assert r.json() == {"changed": 2, "kept_status": 0}
    a2, b2 = _get(client, a["id"]), _get(client, b["id"])
    assert (a2["asking_price"], a2["status"], a2["location"], a2["cost"], a2["serial"]) == (175.5, "listed", "Old", 100, "B-1")
    assert (b2["asking_price"], b2["status"], b2["cost"]) == (175.5, "listed", 55)


def test_bulk_is_all_or_nothing_and_leaves_sold_status_alone(client, make_item):
    a, b = make_item(), make_item()
    client.post(f"/api/items/{b['id']}/sales", json={"quantity": 1, "sold_price": 100})
    r = client.post("/api/items/bulk", json={"ids": [a["id"], b["id"]], "status": "ready", "location": "Shelf 9"})
    assert r.json() == {"changed": 2, "kept_status": 1}
    assert (_get(client, b["id"])["status"], _get(client, b["id"])["location"]) == ("sold", "Shelf 9")
    assert client.post("/api/items/bulk", json={"ids": [a["id"], 999999], "location": "Gone"}).status_code == 404
    assert _get(client, a["id"])["location"] == "Shelf 9"
    assert client.post("/api/items/bulk", json={"ids": [a["id"]]}).status_code == 400
    assert client.post("/api/items/bulk", json={"ids": [], "location": "x"}).status_code == 422
    assert client.post("/api/items/bulk", json={"ids": [a["id"]], "status": "sold"}).status_code == 400


# ---------------------------------------------------------------- laptops of the same model
def test_same_model_lists_the_others_with_their_differences(client, laptop, make_item):
    key, gb16, gb32 = _options(client, laptop, "RAM", "16GB", "32GB")
    brand, hp = _options(client, laptop, "Brand", "HP")
    model = next(f["key"] for f in laptop["fields"] if f["label"] == "Model")
    a = make_item(serial="M-1", specs={brand: hp, model: "ZZBook 14", key: gb16})
    b = make_item(serial="M-2", specs={brand: hp, model: "zzbook 14", key: gb32})        # typed differently, still the same model
    make_item(serial="M-3", specs={brand: hp, model: "ZZBook 15"})
    got = _get(client, a["id"])
    assert got["model"] == "HP ZZBook 14" and [x["id"] for x in got["same_model"]] == [b["id"]]
    assert {"label": "RAM", "value": "32GB"}.items() <= next(s for s in got["same_model"][0]["spec_text"] if s["label"] == "RAM").items()
    assert _get(client, make_item()["id"])["same_model"] == []                           # no model filled in: nothing to group on


# ---------------------------------------------------------------- old databases
def test_migration_v6_to_v7_builds_units(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE items (id INTEGER PRIMARY KEY, asset_tag TEXT, quantity INTEGER, serial TEXT);
        CREATE TABLE sales (id INTEGER PRIMARY KEY, item_id INTEGER, quantity INTEGER);
        CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO items VALUES (1, 'FL-000001', 3, 'S1' || char(10) || 'S2'), (2, 'FL-000002', 1, 'ONLY');
        INSERT INTO sales VALUES (1, 1, 2);
        INSERT INTO settings VALUES ('next_asset_no', '3');
    """)
    db.migrate_v6_to_v7(conn)
    units = conn.execute("SELECT item_id, asset_tag, serial, sale_id FROM units ORDER BY id").fetchall()
    assert units == [(1, "FL-000001", "S1", 1), (1, "FL-000003", "S2", 1), (1, "FL-000004", None, None), (2, "FL-000002", "ONLY", None)]
    conn.close()


def test_migration_v7_to_v8_collapses_untracked_units():
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
        CREATE TABLE categories (id INTEGER PRIMARY KEY, name TEXT, sort INTEGER);
        CREATE TABLE items (id INTEGER PRIMARY KEY, category_id INTEGER, asset_tag TEXT);
        CREATE TABLE units (id INTEGER PRIMARY KEY, item_id INTEGER, asset_tag TEXT, serial TEXT, sale_id INTEGER);
        INSERT INTO categories VALUES (1, 'Laptop', 0), (2, 'RAM', 1);
        INSERT INTO items VALUES (1, 1, 'FL-000001'), (2, 2, 'FL-000004');
        INSERT INTO units VALUES (1,1,'FL-000001',NULL,NULL),(2,1,'FL-000002',NULL,NULL),(3,2,'FL-000004',NULL,7),(4,2,'FL-000005',NULL,NULL);
    """)
    db.migrate_v7_to_v8(conn)
    assert conn.execute("SELECT name, track_units FROM categories ORDER BY id").fetchall() == [("Laptop", 1), ("RAM", 0)]
    assert conn.execute("SELECT item_id, asset_tag, sale_id FROM units ORDER BY id").fetchall() == [(1, "FL-000001", None), (1, "FL-000002", None), (2, "FL-000004", None)]


def test_migration_v8_to_v9_adds_unit_specs():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE units (id INTEGER PRIMARY KEY, item_id INTEGER)")
    conn.execute("INSERT INTO units VALUES (1, 1)")
    db.migrate_v8_to_v9(conn)
    assert conn.execute("SELECT specs FROM units").fetchone() == ("{}",)

V9 = """
    CREATE TABLE categories (id INTEGER PRIMARY KEY, name TEXT, track_units INTEGER);
    CREATE TABLE items (id INTEGER PRIMARY KEY, title TEXT, category_id INTEGER, status TEXT, quantity INTEGER, serial TEXT, asset_tag TEXT, cost_cents INTEGER, specs TEXT);
    CREATE UNIQUE INDEX idx_items_asset_tag ON items(asset_tag COLLATE NOCASE);
    CREATE TABLE units (id INTEGER PRIMARY KEY, item_id INTEGER, asset_tag TEXT, serial TEXT, sale_id INTEGER, specs TEXT NOT NULL DEFAULT '{}');
    CREATE TABLE listings (id INTEGER PRIMARY KEY, item_id INTEGER, url TEXT, active INTEGER);
    CREATE TABLE photos (id INTEGER PRIMARY KEY, item_id INTEGER, filename TEXT, thumb TEXT, sort INTEGER, is_cover INTEGER);
    CREATE TABLE sales (id INTEGER PRIMARY KEY, item_id INTEGER, quantity INTEGER, shipped INTEGER, sold_price_cents INTEGER, shipping_charged_cents INTEGER,
                        shipping_cost_cents INTEGER, fee_fixed_cents INTEGER, fee_amount_cents INTEGER);
    INSERT INTO categories VALUES (1, 'Laptop', 1), (2, 'RAM', 0);
    INSERT INTO items VALUES (1, 'EliteBook', 1, 'listed', 4, 'A', 'FL-000001', 20000, '{"ram": 7, "ssd": 5, "color": 3}'),
                             (2, 'DDR4', 2, 'ready', 50, 'LOT', 'FL-000005', 500, '{"ram": 7}'),
                             (3, 'Single', 1, 'ready', 1, 'Z', 'FL-000006', NULL, '{}');
    INSERT INTO units VALUES (1, 1, 'FL-000001', 'A', NULL, '{}'), (2, 1, 'FL-000002', 'B', 1, '{"ram": 8, "color": null}'),
                             (3, 1, 'FL-000003', NULL, 1, '{}'), (4, 1, 'FL-000004', 'D', 2, '{}'),
                             (5, 2, 'FL-000005', 'LOT', NULL, '{}'), (6, 3, 'FL-000006', 'Z', NULL, '{}');
    INSERT INTO listings VALUES (1, 1, 'https://ebay.ca/x', 1);
    INSERT INTO photos VALUES (1, 1, 'p.jpg', 'p_t.jpg', 0, 1);
    INSERT INTO sales VALUES (1, 1, 2, 0, 30001, 1500, 999, 30, 3901), (2, 1, 1, 1, 14000, 0, 0, 0, 0), (3, 2, 10, 0, 9000, 0, 0, 0, 0);
"""


def _v9(extra=""):
    conn = sqlite3.connect(":memory:")
    conn.executescript(V9 + extra)
    return conn


def test_migration_v10_makes_one_item_per_laptop():
    conn = _v9()
    db.migrate_v9_to_v10(conn)
    items = {r["asset_tag"]: dict(r) for r in conn.execute("SELECT * FROM items")}
    assert {t: (i["serial"], i["quantity"], i["status"], i["cost_cents"]) for t, i in items.items()} == {
        "FL-000001": ("A", 1, "listed", 20000), "FL-000002": ("B", 1, "sold", 20000), "FL-000003": (None, 1, "sold", 20000),
        "FL-000004": ("D", 1, "shipped", 20000), "FL-000005": ("LOT", 50, "ready", 500), "FL-000006": ("Z", 1, "ready", None)}
    specs = {t: json.loads(i["specs"]) for t, i in items.items()}
    assert specs["FL-000001"] == {"ram": 7, "ssd": 5, "color": 3}
    assert specs["FL-000002"] == {"ram": 8, "ssd": 5}                                    # its own RAM, and the colour was blanked on this one
    assert items["FL-000001"]["id"] == 1                                                 # old links to the item still open its first laptop
    assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='units'").fetchone()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 10


def test_migration_v10_splits_a_sale_without_losing_a_cent():
    conn = _v9()
    money = "SUM(sold_price_cents), SUM(shipping_charged_cents), SUM(shipping_cost_cents), SUM(fee_fixed_cents), SUM(fee_amount_cents), SUM(quantity)"
    before = conn.execute(f"SELECT {money} FROM sales").fetchone()
    db.migrate_v9_to_v10(conn)
    assert tuple(conn.execute(f"SELECT {money} FROM sales").fetchone()) == tuple(before)
    sold = {r["asset_tag"]: (r["quantity"], r["sold_price_cents"]) for r in conn.execute("SELECT i.asset_tag, s.* FROM sales s JOIN items i ON i.id = s.item_id")}
    assert sold == {"FL-000002": (1, 15001), "FL-000003": (1, 15000), "FL-000004": (1, 14000), "FL-000005": (10, 9000)}


def test_migration_v10_copies_photos_and_listings():
    conn = _v9()
    db.migrate_v9_to_v10(conn)
    tag = "SELECT i.asset_tag, {} FROM {} x JOIN items i ON i.id = x.item_id"
    assert {r[0]: r[1] for r in conn.execute(tag.format("x.filename", "photos"))} == {f"FL-00000{n}": "p.jpg" for n in (1, 2, 3, 4)}
    assert {r[0]: r[1] for r in conn.execute(tag.format("x.active", "listings"))} == {
        "FL-000001": 1, "FL-000002": 0, "FL-000003": 0, "FL-000004": 0}                  # a sold laptop is not for sale any more


def test_migration_v10_changes_nothing_when_it_fails():
    conn = _v9("INSERT INTO units VALUES (7, 3, 'FL-000001', 'CLASH', NULL, '{}');")     # the same tag twice: this must not end half converted
    try:
        db.migrate_v9_to_v10(conn)
        raise AssertionError("the clash was not noticed")
    except sqlite3.IntegrityError:
        pass
    assert conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 3 and conn.execute("SELECT COUNT(*) FROM units").fetchone()[0] == 7


def test_share_adds_up_to_the_total():
    for total in (0, 1, 100, 10001, -5):
        for parts in (1, 2, 3, 7):
            pieces = [db.share(total, parts, n) for n in range(parts)]
            assert sum(pieces) == total and max(pieces) - min(pieces) <= 1
