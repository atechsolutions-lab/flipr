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
        assert client.get(f"/api/tag/{u['asset_tag']}").json() == {"id": item["id"], "unit_id": u["id"], "tracked": True}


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


def _category(client, name, track):
    return client.post("/api/categories", json={"name": name, "track_units": track}).json()["id"]


def test_tracked_category_serials_set_the_quantity(client, laptop):
    r = client.post("/api/items", json={"title": "Fleet", "category_id": laptop["id"], "serial": "A\nB\nC"}).json()
    assert r["quantity"] == 3 and [u["serial"] for u in r["units"]] == ["A", "B", "C"]
    # drop the middle serial: quantity follows, the right unit goes
    b = r["units"][1]["id"]
    kept = [{"id": u["id"], "serial": u["serial"]} for u in r["units"] if u["id"] != b]
    r2 = client.patch(f"/api/items/{r['id']}", json={"units": kept + [{"serial": "D"}]}).json()
    assert r2["quantity"] == 3 and [u["serial"] for u in r2["units"]] == ["A", "C", "D"]


def test_untracked_category_is_just_a_quantity(client):
    cat = _category(client, "Bulk RAM test", False)
    r = client.post("/api/items", json={"title": "DDR4", "category_id": cat, "quantity": 50}).json()
    assert r["quantity"] == 50 and len(r["units"]) == 1
    sold = client.post(f"/api/items/{r['id']}/sales", json={"quantity": 10, "sold_price": 100}).json()
    assert sold["remaining"] == 40 and len(sold["units"]) == 1 and not sold["units"][0]["sold"]
    more = client.patch(f"/api/items/{r['id']}", json={"quantity": 60}).json()
    assert len(more["units"]) == 1


def test_switching_a_category_to_tracked_and_back(client):
    cat = _category(client, "Switch test", False)
    r = client.post("/api/items", json={"title": "Thing", "category_id": cat, "quantity": 3}).json()
    assert len(r["units"]) == 1
    client.patch(f"/api/categories/{cat}", json={"track_units": True})
    assert len(client.get(f"/api/items/{r['id']}").json()["units"]) == 3
    client.patch(f"/api/categories/{cat}", json={"track_units": False})
    assert len(client.get(f"/api/items/{r['id']}").json()["units"]) == 1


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


def _ram_setup(client, laptop):
    ram = next(f for f in laptop["fields"] if f["label"] == "RAM")
    lst = next(l for l in client.get("/api/meta").json()["lists"] if l["id"] == ram["list_id"])
    opt = {o["value"]: o["id"] for o in lst["options"]}
    return ram["key"], opt["16GB"], opt["32GB"]


def test_unit_specs_override_only_what_differs(client, laptop, make_item):
    key, gb16, gb32 = _ram_setup(client, laptop)
    item = make_item(quantity=2, specs={key: gb32}, serial="A\nB")
    a, b = item["units"]
    # unit A is really a 16GB machine
    r = client.patch(f"/api/units/{a['id']}", json={"specs": {**item["specs"], key: gb16}}).json()
    ua, ub = r["units"]
    assert ua["specs"][key] == gb16 and ua["custom"] == [key]
    assert ub["specs"][key] == gb32 and ub["custom"] == []
    assert r["specs"][key] == gb32                       # the item itself is untouched
    # the rest keeps following the item: change the item and B follows, A keeps its own
    gb_other = next(o["id"] for o in next(l for l in client.get("/api/meta").json()["lists"] if l["name"] == "RAM size")["options"] if o["value"] == "8GB")
    r = client.patch(f"/api/items/{item['id']}", json={"specs": {key: gb_other}}).json()
    assert r["units"][0]["specs"][key] == gb16 and r["units"][1]["specs"][key] == gb_other
    # putting the unit back to the item's value drops the override
    r = client.patch(f"/api/units/{a['id']}", json={"specs": {key: gb_other}}).json()
    assert r["units"][0]["custom"] == []


def test_unit_can_blank_a_spec_and_edit_its_serial(client, laptop, make_item):
    key, gb16, gb32 = _ram_setup(client, laptop)
    item = make_item(specs={key: gb32})
    u = item["units"][0]
    r = client.patch(f"/api/units/{u['id']}", json={"serial": "NEW-SN", "specs": {}}).json()
    assert r["units"][0]["serial"] == "NEW-SN" and key not in r["units"][0]["specs"] and r["units"][0]["custom"] == [key]
    assert client.get(f"/api/units/{u['id']}").json()["id"] == item["id"]
    assert client.patch("/api/units/999999", json={"serial": "x"}).status_code == 404


def test_migration_v8_to_v9_adds_unit_specs():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE units (id INTEGER PRIMARY KEY, item_id INTEGER)")
    conn.execute("INSERT INTO units VALUES (1, 1)")
    db.migrate_v8_to_v9(conn)
    assert conn.execute("SELECT specs FROM units").fetchone() == ("{}",)


# ---------------------------------------------------------------- units that hold data are never dropped silently
def test_tracking_cannot_be_turned_off_while_units_hold_serials(client):
    cat = _category(client, "Fleet laptops", True)
    item = client.post("/api/items", json={"title": "Fleet", "category_id": cat, "serial": "A\nB\nC"}).json()
    r = client.patch(f"/api/categories/{cat}", json={"track_units": False, "name": "Renamed"})
    assert r.status_code == 409 and "Fleet" in r.json()["detail"]
    now = client.get(f"/api/items/{item['id']}").json()
    assert now["units"] == item["units"] and now["category"] == "Fleet laptops"          # nothing changed at all


def test_item_with_serials_cannot_move_to_a_category_without_units(client, make_item):
    bulk = _category(client, "Bulk parts", False)
    item = make_item(serial="A\nB")
    first = item["units"][0]
    r = client.patch(f"/api/items/{item['id']}", json={"category_id": bulk, "units": [{"id": first["id"], "serial": "A"}]})
    assert r.status_code == 409
    assert client.get(f"/api/items/{item['id']}").json()["units"] == item["units"]
    single = make_item(serial="ONLY")                                                     # one unit: nothing to lose, so it may move
    moved = client.patch(f"/api/items/{single['id']}", json={"category_id": bulk})
    assert moved.status_code == 200 and moved.json()["units"][0]["serial"] == "ONLY"


def test_unit_with_own_specs_also_blocks_the_switch(client, laptop, make_item):
    key, gb16, gb32 = _ram_setup(client, laptop)
    item = make_item(quantity=2, specs={key: gb32})
    client.patch(f"/api/units/{item['units'][1]['id']}", json={"specs": {key: gb16}})
    bulk = _category(client, "Bulk parts 2", False)
    assert client.patch(f"/api/items/{item['id']}", json={"category_id": bulk}).status_code == 409


# ---------------------------------------------------------------- a sale takes the units you picked
def _sell(client, item, *serials, **kw):
    ids = [u["id"] for u in item["units"] if u["serial"] in serials]
    return client.post(f"/api/items/{item['id']}/sales", json={"quantity": len(serials), "sold_price": 100, "unit_ids": ids, **kw})


def _sold(item):
    return [u["serial"] for u in item["units"] if u["sold"]]


def test_sale_takes_the_picked_unit(client, make_item):
    item = make_item(serial="A\nB\nC")
    r = _sell(client, item, "B")
    assert r.status_code == 200 and _sold(r.json()) == ["B"]
    r = _sell(client, r.json(), "C")
    assert _sold(r.json()) == ["B", "C"]


def test_editing_a_sale_can_correct_the_unit(client, make_item):
    item = _sell(client, make_item(serial="A\nB\nC"), "A").json()
    sale = item["sales"][0]
    unit = {u["serial"]: u for u in item["units"]}
    r = client.put(f"/api/sales/{sale['id']}", json={"quantity": 1, "sold_price": 100, "unit_ids": [unit["C"]["id"]]}).json()
    assert _sold(r) == ["C"] and r["remaining"] == 2
    r = client.put(f"/api/sales/{sale['id']}", json={"quantity": 1, "sold_price": 120}).json()   # no units sent: they stay as they are
    assert _sold(r) == ["C"]


def test_sale_refuses_units_that_do_not_fit(client, make_item):
    item = _sell(client, make_item(serial="A\nB"), "A").json()
    a, b = item["units"]
    other = make_item(serial="X")["units"][0]
    url = f"/api/items/{item['id']}/sales"
    for ids in ([a["id"]], [other["id"]], [], [b["id"], a["id"]]):                       # already sold, someone else's, none, too many
        assert client.post(url, json={"quantity": 1, "sold_price": 5, "unit_ids": ids}).status_code == 400, ids
    after = client.get(f"/api/items/{item['id']}").json()
    assert len(after["sales"]) == 1 and _sold(after) == ["A"]                            # a refused sale leaves nothing behind


# ---------------------------------------------------------------- lists and fields know about per-unit specs
def test_option_used_by_one_unit_counts_as_used_and_survives_a_merge(client, laptop, make_item):
    key, gb16, gb32 = _ram_setup(client, laptop)
    list_id = next(f["list_id"] for f in laptop["fields"] if f["key"] == key)
    odd = client.post(f"/api/lists/{list_id}/options", json={"value": "24 GB odd"}).json()["id"]
    item = make_item(quantity=2, specs={key: gb32}, serial="A\nB")
    b = item["units"][1]["id"]
    client.patch(f"/api/units/{b}", json={"specs": {**item["specs"], key: odd}})
    assert client.get("/api/options/usage").json()[str(odd)] == 1
    assert client.delete(f"/api/options/{odd}").status_code == 409
    assert client.post(f"/api/options/{odd}/merge", json={"into_id": gb16}).status_code == 200
    unit = client.get(f"/api/items/{item['id']}").json()["units"][1]
    assert unit["specs"][key] == gb16 and unit["custom"] == [key]


def test_merging_into_the_items_own_value_drops_the_override(client, laptop, make_item):
    key, gb16, gb32 = _ram_setup(client, laptop)
    list_id = next(f["list_id"] for f in laptop["fields"] if f["key"] == key)
    twin = client.post(f"/api/lists/{list_id}/options", json={"value": "32 GB twin"}).json()["id"]
    item = make_item(quantity=2, specs={key: gb32})
    client.patch(f"/api/units/{item['units'][0]['id']}", json={"specs": {key: twin}})
    client.post(f"/api/options/{twin}/merge", json={"into_id": gb32})
    unit = client.get(f"/api/items/{item['id']}").json()["units"][0]
    assert unit["specs"][key] == gb32 and unit["custom"] == []


def test_hiding_a_field_clears_per_unit_values_too(client, laptop, make_item):
    field = client.post("/api/fields", json={"label": "Unit only note", "type": "text", "category_ids": [laptop["id"]]}).json()
    item = make_item(quantity=2)
    client.patch(f"/api/units/{item['units'][0]['id']}", json={"specs": {field["key"]: "scratch on lid"}})
    assert client.get(f"/api/fields/{field['id']}/usage").json() == {"items": 1}         # so the app asks before hiding it
    client.delete(f"/api/categories/{laptop['id']}/fields/{field['id']}")
    client.put(f"/api/categories/{laptop['id']}/fields/{field['id']}", json={})
    assert client.get(f"/api/items/{item['id']}").json()["units"][0]["custom"] == []     # the old value does not come back
    client.delete(f"/api/fields/{field['id']}")
