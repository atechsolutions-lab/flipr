"""Every unit of an item has its own asset tag, serial and sale."""
import sqlite3

import db


def test_quantity_makes_one_unit_per_piece_with_own_tags_and_serials(make_item):
    item = make_item(quantity=3, serial="SN-A\nSN-B\nSN-C")
    units = item["units"]
    assert len(units) == 3
    assert len({u["asset_tag"] for u in units}) == 3
    assert [u["serial"] for u in units] == ["SN-A", "SN-B", "SN-C"]
    assert item["asset_tag"] == units[0]["asset_tag"]


def test_every_unit_tag_finds_the_item(client, make_item):
    item = make_item(quantity=2)
    for u in item["units"]:
        assert client.get(f"/api/tag/{u['asset_tag']}").json() == {"id": item["id"], "unit_id": u["id"]}


def test_edit_serials_and_grow_and_shrink(client, make_item):
    item = make_item(quantity=2)
    first, second = item["units"]
    r = client.patch(f"/api/items/{item['id']}", json={"quantity": 3, "units": [
        {"id": first["id"], "serial": "ONE"}, {"id": second["id"], "serial": "TWO"}, {"serial": "THREE"}]}).json()
    assert [u["serial"] for u in r["units"]] == ["ONE", "TWO", "THREE"]
    assert [u["asset_tag"] for u in r["units"][:2]] == [first["asset_tag"], second["asset_tag"]]
    r = client.patch(f"/api/items/{item['id']}", json={"quantity": 1}).json()
    assert [u["serial"] for u in r["units"]] == ["ONE"]


def test_sale_takes_units_and_deleting_it_frees_them(client, make_item):
    item = make_item(quantity=3)
    sale = client.post(f"/api/items/{item['id']}/sales", json={"quantity": 2, "sold_price": 100}).json()
    assert [u["sold"] for u in sale["units"]] == [True, True, False]
    sid = sale["sales"][0]["id"]
    freed = client.delete(f"/api/sales/{sid}").json()
    assert [u["sold"] for u in freed["units"]] == [False, False, False]


def test_shrinking_keeps_sold_units_and_drops_free_ones(client, make_item):
    item = make_item(quantity=2)
    client.post(f"/api/items/{item['id']}/sales", json={"quantity": 1, "sold_price": 50})
    r = client.patch(f"/api/items/{item['id']}", json={"quantity": 1}).json()
    assert len(r["units"]) == 1 and r["units"][0]["sold"]
    assert r["asset_tag"] == r["units"][0]["asset_tag"]


def test_tags_are_never_reused(client, make_item):
    item = make_item(quantity=2)
    gone = item["units"][1]["asset_tag"]
    client.patch(f"/api/items/{item['id']}", json={"quantity": 1})
    again = client.patch(f"/api/items/{item['id']}", json={"quantity": 2}).json()
    assert again["units"][1]["asset_tag"] != gone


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


def test_unit_status_follows_sale_and_shipping(client, make_item):
    item = make_item(quantity=3, status="listed")
    sale = client.post(f"/api/items/{item['id']}/sales", json={"quantity": 1, "sold_price": 50, "shipped": True}).json()
    sale = client.post(f"/api/items/{item['id']}/sales", json={"quantity": 1, "sold_price": 50}).json()
    assert [u["status"] for u in sale["units"]] == ["shipped", "sold", "listed"]
