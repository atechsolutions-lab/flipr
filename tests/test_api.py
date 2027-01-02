import io
import json
import os
import sqlite3
import tempfile
import zipfile
from datetime import date, timedelta

from PIL import Image

import db
import main


def jpeg(size=(60, 40), color="red"):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG")
    return buf.getvalue()


# ---------------------------------------------------------------- items + validation
def test_create_item_stores_dollars_as_cents(client, make_item):
    it = make_item(cost="19.99", asking_price="")           # blank string = not provided
    assert it["cost"] == 19.99 and it["asking_price"] is None
    assert it["remaining"] == 1 and it["status"] == "acquired"


def test_validation_rejects_bad_input(client, laptop):
    base = {"title": "x", "category_id": laptop["id"]}
    assert client.post("/api/items", json={**base, "cost": -5}).status_code == 422
    assert client.post("/api/items", json={**base, "quantity": 0}).status_code == 422
    assert client.post("/api/items", json={**base, "title": ""}).status_code == 422
    assert client.post("/api/items", json={**base, "status": "sold"}).status_code == 400


def test_condition_must_come_from_condition_list(client, make_item, meta):
    brand_list = next(l for l in meta["lists"] if l["name"] == "Brand")
    r = client.post("/api/items", json={"title": "x", "category_id": meta["categories"][0]["id"], "condition_id": brand_list["options"][0]["id"]})
    assert r.status_code == 400


def test_specs_are_sanitized_and_summarised(client, make_item, laptop, meta):
    brand = next(f for f in laptop["fields"] if f["key"] == "brand")
    hp = next(o for l in meta["lists"] if l["id"] == brand["list_id"] for o in l["options"] if o["value"] == "HP")
    it = make_item(specs={"brand": hp["id"], "model": "EliteBook", "battery_health": 92, "bogus": 1})
    assert "bogus" not in it["specs"]
    assert it["summary"] == "HP · EliteBook"


# ---------------------------------------------------------------- dropdown lists
def test_add_option_on_the_fly_is_case_insensitive(client, meta):
    lst = next(l for l in meta["lists"] if l["name"] == "Brand")
    a = client.post(f"/api/lists/{lst['id']}/options", json={"value": "Framework"}).json()
    b = client.post(f"/api/lists/{lst['id']}/options", json={"value": "framework"}).json()
    assert a["id"] == b["id"]


def test_option_in_use_cannot_be_deleted_but_can_be_merged(client, make_item, laptop, meta):
    brand = next(f for f in laptop["fields"] if f["key"] == "brand")
    lst = next(l for l in meta["lists"] if l["id"] == brand["list_id"])
    old = client.post(f"/api/lists/{lst['id']}/options", json={"value": "Hewlett-Packard"}).json()
    new = client.post(f"/api/lists/{lst['id']}/options", json={"value": "HP Inc"}).json()
    it = make_item(specs={"brand": old["id"]})
    assert client.delete(f"/api/options/{old['id']}").status_code == 409
    assert client.post(f"/api/options/{old['id']}/merge", json={"into_id": new["id"]}).status_code == 200
    assert client.get(f"/api/items/{it['id']}").json()["specs"]["brand"] == new["id"]


def test_changing_a_fields_list_is_blocked_while_values_exist(client, make_item, laptop, meta):
    cpu_list = next(l for l in meta["lists"] if l["name"] == "CPU")
    # a throwaway category so we don't disturb the others
    cat = client.post("/api/categories", json={"name": "Gizmo"}).json()
    f = client.post("/api/fields", json={"label": "Chip", "type": "dropdown", "list_id": cpu_list["id"], "category_ids": [cat["id"]]}).json()
    opt = client.post(f"/api/lists/{cpu_list['id']}/options", json={"value": "Test CPU"}).json()
    it = client.post("/api/items", json={"title": "g", "category_id": cat["id"], "specs": {"chip": opt["id"]}}).json()
    brand_list = next(l for l in meta["lists"] if l["name"] == "Brand")
    assert client.patch(f"/api/fields/{f['id']}", json={"list_id": brand_list["id"]}).status_code == 409
    # deleting the field removes its values from items
    assert client.delete(f"/api/fields/{f['id']}").status_code == 200
    assert client.get(f"/api/items/{it['id']}").json()["specs"] == {}


# ---------------------------------------------------------------- sales, stock and status rules
def test_fee_and_profit_math_in_cents(client, make_item):
    it = make_item(cost="19.99", quantity=4)
    r = client.post(f"/api/items/{it['id']}/sales", json={"quantity": 4, "sold_price": 100, "shipping_charged": 10,
                    "shipping_cost": 8, "fee_pct": 13, "fee_fixed": 0.3, "platform_id": 1}).json()
    s = r["sales"][0]
    assert s["fee_amount"] == 14.60                # (100 + 10) x 13% + 0.30
    assert s["net_proceeds"] == 87.40              # 110 - 14.60 - 8
    assert s["profit"] == 7.44                     # 87.40 - 4 x 19.99


def test_manual_fee_override(client, make_item):
    it = make_item()
    s = client.post(f"/api/items/{it['id']}/sales", json={"sold_price": 100, "fee_pct": 13, "fee_amount": 5}).json()["sales"][0]
    assert s["fee_amount"] == 5


def test_partial_sales_and_status_follow_the_units(client, make_item):
    it = make_item(quantity=10)
    r1 = client.post(f"/api/items/{it['id']}/sales", json={"quantity": 4, "sold_price": 100}).json()
    assert (r1["remaining"], r1["status"]) == (6, "acquired")
    assert client.post(f"/api/items/{it['id']}/sales", json={"quantity": 7, "sold_price": 1}).status_code == 400   # oversell
    r2 = client.post(f"/api/items/{it['id']}/sales", json={"quantity": 6, "sold_price": 150, "shipped": True}).json()
    assert (r2["remaining"], r2["status"]) == (0, "sold")                                                           # one unshipped sale
    # sold/shipped can't be set by hand, and a sold-out item's status is locked
    assert client.patch(f"/api/items/{it['id']}", json={"status": "listed"}).status_code == 400
    assert client.patch(f"/api/items/{it['id']}", json={"quantity": 5}).status_code == 400
    # deleting a sale puts units back in stock
    back = client.delete(f"/api/sales/{r2['sales'][1]['id']}").json()
    assert (back["remaining"], back["status"]) == (6, "ready")


def test_editing_a_sale_rechecks_units(client, make_item):
    it = make_item(quantity=5)
    sale = client.post(f"/api/items/{it['id']}/sales", json={"quantity": 2, "sold_price": 10}).json()["sales"][0]
    assert client.put(f"/api/sales/{sale['id']}", json={"quantity": 5, "sold_price": 10}).status_code == 200
    assert client.put(f"/api/sales/{sale['id']}", json={"quantity": 6, "sold_price": 10}).status_code == 400


def test_sold_item_is_not_counted_as_stock(client, make_item):
    it = make_item(quantity=2)
    client.post(f"/api/items/{it['id']}/sales", json={"quantity": 2, "sold_price": 50})
    d = client.get("/api/dashboard").json()
    assert d["all_time"]["units"] >= 2
    assert all(i["id"] != it["id"] for i in d["oldest"])


def test_missing_cost_is_flagged(client, make_item):
    it = make_item(cost="")
    r = client.post(f"/api/items/{it['id']}/sales", json={"sold_price": 50}).json()
    assert r["missing_cost"] is True
    assert client.get("/api/dashboard").json()["missing_cost"] >= 1


# ---------------------------------------------------------------- listings
def test_listing_links_must_be_http(client, make_item):
    it = make_item()
    assert client.post(f"/api/items/{it['id']}/listings", json={"platform_id": 1, "url": "javascript:alert(1)"}).status_code == 422
    assert client.post(f"/api/items/{it['id']}/listings", json={"platform_id": 1, "url": "https://ebay.ca/x", "price": 30}).status_code == 200
    assert client.get(f"/api/items/{it['id']}").json()["status"] == "listed"


# ---------------------------------------------------------------- photos
def test_photo_upload_strips_to_jpeg_and_sets_cover(client, make_item):
    it = make_item()
    saved = client.post(f"/api/items/{it['id']}/photos", files=[("files", ("a.jpg", jpeg((3000, 2000)), "image/jpeg"))]).json()
    assert saved[0]["is_cover"] == 1
    img = Image.open(os.path.join(db.PHOTO_DIR, saved[0]["filename"]))
    assert max(img.size) == 1600


def test_a_transparent_picture_gets_a_white_background(client, make_item):
    it = make_item()
    buf = io.BytesIO()
    Image.new("RGBA", (30, 20), (0, 0, 0, 0)).save(buf, "PNG")      # JPEG has no transparency: without a background it turns black
    saved = client.post(f"/api/items/{it['id']}/photos", files=[("files", ("a.png", buf.getvalue(), "image/png"))]).json()
    for name in (saved[0]["filename"], saved[0]["thumb"]):
        assert Image.open(os.path.join(db.PHOTO_DIR, name)).getpixel((5, 5)) == (255, 255, 255)


def test_bad_file_in_a_batch_saves_nothing(client, make_item):
    it = make_item()
    before = set(os.listdir(db.PHOTO_DIR))
    r = client.post(f"/api/items/{it['id']}/photos", files=[("files", ("a.jpg", jpeg(), "image/jpeg")),
                                                            ("files", ("b.txt", b"not an image", "text/plain"))])
    assert r.status_code == 400
    assert set(os.listdir(db.PHOTO_DIR)) == before
    assert client.get(f"/api/items/{it['id']}").json()["photos"] == []


def test_deleting_item_removes_photo_files(client, make_item):
    it = make_item()
    saved = client.post(f"/api/items/{it['id']}/photos", files=[("files", ("a.jpg", jpeg(), "image/jpeg"))]).json()
    client.delete(f"/api/items/{it['id']}")
    assert not os.path.exists(os.path.join(db.PHOTO_DIR, saved[0]["filename"]))


# ---------------------------------------------------------------- export, auth, health
def test_csv_has_bom_and_blocks_formulas(client, make_item):
    make_item(title="=HYPERLINK(\"http://x\")")
    raw = client.get("/api/export.csv").content
    assert raw.startswith(b"\xef\xbb\xbf")
    assert b"'=HYPERLINK" in raw


def test_backup_zip_has_database_and_photos(client, make_item):
    import sqlite3
    import tempfile
    import zipfile
    it = make_item(title="Backup me")
    saved = client.post(f"/api/items/{it['id']}/photos", files=[("files", ("a.jpg", jpeg(), "image/jpeg"))]).json()
    r = client.get("/api/backup.zip")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/zip"
    assert "flipr-backup-" in r.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert "photos/" + saved[0]["filename"] in z.namelist()
    manifest = json.loads(z.read("manifest.json"))
    assert manifest["app_version"] == main.APP_VERSION and manifest["schema_version"] == db.SCHEMA_VERSION
    with tempfile.TemporaryDirectory() as d:          # the snapshot must be a real, readable database containing our item
        z.extract("inventory.db", d)
        conn = sqlite3.connect(os.path.join(d, "inventory.db"))
        assert conn.execute("SELECT COUNT(*) FROM items WHERE title = 'Backup me'").fetchone()[0] == 1
        conn.close()


def platform(client, name):
    return next(p for p in client.get("/api/meta").json()["platforms"] if p["name"] == name)


def test_platform_usage_count_and_archive(client, make_item):
    made = client.post("/api/platforms", json={"name": "Archive Test", "fee_pct": 5}).json()
    assert platform(client, "Archive Test")["uses"] == 0 and platform(client, "Archive Test")["archived"] is False
    it = make_item(title="On archive test")
    assert client.post(f"/api/items/{it['id']}/listings", json={"platform_id": made["id"], "price": 10}).status_code == 200
    assert platform(client, "Archive Test")["uses"] == 1
    assert client.delete(f"/api/platforms/{made['id']}").status_code == 409          # in use: archive instead

    assert client.patch(f"/api/platforms/{made['id']}", json={"archived": True}).status_code == 200
    assert platform(client, "Archive Test")["archived"] is True
    other = make_item(title="Second")
    assert client.post(f"/api/items/{other['id']}/listings", json={"platform_id": made["id"]}).status_code == 409
    sale = {"quantity": 1, "sold_price": 20, "fee_pct": 5, "platform_id": made["id"]}
    assert client.post(f"/api/items/{other['id']}/sales", json=sale).status_code == 409

    assert client.patch(f"/api/platforms/{made['id']}", json={"archived": False}).status_code == 200
    assert client.post(f"/api/items/{other['id']}/sales", json=sale).status_code == 200


def test_existing_sale_keeps_archived_platform(client, make_item):
    made = client.post("/api/platforms", json={"name": "Keep Me", "fee_pct": 1}).json()
    it = make_item(title="Keeps platform")
    sale = {"quantity": 1, "sold_price": 20, "fee_pct": 1, "platform_id": made["id"]}
    r = client.post(f"/api/items/{it['id']}/sales", json=sale).json()
    sale_id = r["sales"][0]["id"]
    client.patch(f"/api/platforms/{made['id']}", json={"archived": True})
    assert client.put(f"/api/sales/{sale_id}", json={**sale, "sold_price": 25}).status_code == 200    # editing is still fine


def test_settings_defaults_save_and_validate(client):
    d = client.get("/api/meta").json()["settings"]
    assert d == {"default_status": "acquired", "default_platform_id": None, "currency": "CAD", "stale_days": 60, "public_url": ""}
    r = client.patch("/api/settings", json={"default_status": "listed", "currency": "USD", "stale_days": 30})
    assert r.status_code == 200 and r.json()["currency"] == "USD"
    assert client.get("/api/meta").json()["settings"]["default_status"] == "listed"       # survives a reload
    assert client.patch("/api/settings", json={"default_status": "sold"}).status_code == 422   # sold/shipped are derived
    assert client.patch("/api/settings", json={"currency": "XXX"}).status_code == 422
    assert client.patch("/api/settings", json={"stale_days": 0}).status_code == 422
    assert client.patch("/api/settings", json={"stale_days": None}).status_code == 422
    assert client.patch("/api/settings", json={"default_platform_id": 999999}).status_code == 404
    client.patch("/api/settings", json={"default_status": "acquired", "currency": "CAD", "stale_days": 60})   # put back for other tests


def test_default_platform_clears_when_archived(client):
    made = client.post("/api/platforms", json={"name": "Default Me", "fee_pct": 2}).json()
    assert client.patch("/api/settings", json={"default_platform_id": made["id"]}).json()["default_platform_id"] == made["id"]
    client.patch(f"/api/platforms/{made['id']}", json={"archived": True})
    assert client.get("/api/meta").json()["settings"]["default_platform_id"] is None
    assert client.patch("/api/settings", json={"default_platform_id": made["id"]}).status_code == 409   # archived: cannot be the default
    assert client.patch("/api/settings", json={"default_platform_id": None}).status_code == 200


def test_dashboard_counts_stale_items(client, make_item):
    old = (date.today() - timedelta(days=90)).isoformat()
    make_item(title="Stale one", date_acquired=old)
    make_item(title="Fresh one", date_acquired=date.today().isoformat())
    client.patch("/api/settings", json={"stale_days": 60})
    before = client.get("/api/dashboard").json()["stale_count"]
    assert before >= 1
    client.patch("/api/settings", json={"stale_days": 3650})
    assert client.get("/api/dashboard").json()["stale_count"] < before
    client.patch("/api/settings", json={"stale_days": 60})


def make_zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return buf.getvalue()


def restore(client, data, name="backup.zip"):
    return client.post("/api/restore", files={"file": (name, data, "application/zip")})


def test_restore_brings_back_items_and_photos(client, make_item):
    keep = make_item(title="Restore keeps me")
    photo = client.post(f"/api/items/{keep['id']}/photos", files=[("files", ("a.jpg", jpeg(), "image/jpeg"))]).json()[0]
    backup = client.get("/api/backup.zip").content

    gone = make_item(title="Added after the backup")
    client.delete(f"/api/items/{keep['id']}")                          # also deletes the photo files
    assert not os.path.exists(os.path.join(db.PHOTO_DIR, photo["filename"]))

    r = restore(client, backup)
    assert r.status_code == 200, r.text
    assert r.json()["items"] >= 1 and r.json()["photos"] >= 1
    assert r.json()["backup_app_version"] == main.APP_VERSION                   # read from the backup's manifest
    assert client.get(f"/api/items/{keep['id']}").status_code == 200   # back
    assert client.get(f"/api/items/{gone['id']}").status_code == 404   # created after the backup: gone
    assert os.path.exists(os.path.join(db.PHOTO_DIR, photo["filename"]))
    assert client.get("/photos/" + photo["filename"]).status_code == 200
    safety = os.path.join(db.DATA_DIR, "safety")
    assert any(n.startswith("before-restore-") for n in os.listdir(safety))     # a way back was saved
    assert client.get("/api/meta").status_code == 200                           # app still healthy afterwards


def test_a_stray_file_in_the_photos_folder_does_not_spoil_the_backup(client, make_item):
    # a Mac browsing the data folder over the network leaves .DS_Store behind; restore refused the whole backup
    make_item(title="Backed up beside a stray file")
    stray = os.path.join(db.PHOTO_DIR, ".DS_Store")
    with open(stray, "wb") as fh:
        fh.write(b"x")
    try:
        r = restore(client, client.get("/api/backup.zip").content)
        assert r.status_code == 200, r.text
    finally:
        if os.path.exists(stray):
            os.remove(stray)


def test_restore_safety_copy_holds_the_replaced_data(client, make_item):
    backup = client.get("/api/backup.zip").content
    marker = make_item(title="Only in the safety copy")
    assert restore(client, backup).status_code == 200
    safety = os.path.join(db.DATA_DIR, "safety")
    newest = sorted(os.listdir(safety))[-1]
    with zipfile.ZipFile(os.path.join(safety, newest)) as z, tempfile.TemporaryDirectory() as d:
        z.extract("inventory.db", d)
        conn = sqlite3.connect(os.path.join(d, "inventory.db"))
        assert conn.execute("SELECT COUNT(*) FROM items WHERE id = ?", (marker["id"],)).fetchone()[0] == 1
        conn.close()


def test_restore_rejects_bad_uploads_and_changes_nothing(client, make_item):
    it = make_item(title="Must survive bad restores")
    backup = client.get("/api/backup.zip").content
    with zipfile.ZipFile(io.BytesIO(backup)) as z:
        good_db = z.read("inventory.db")
    bad_cases = {
        "not a zip": b"hello",
        "no database": make_zip({"readme.txt": "x"}),
        "path trick": make_zip({"inventory.db": good_db, "photos/../evil.jpg": "x"}),
        "odd file": make_zip({"inventory.db": good_db, "photos/run.sh": "x"}),
        "damaged db": make_zip({"inventory.db": b"this is not sqlite" * 100}),
        "empty db": make_zip({"inventory.db": b""}),
    }
    for label, data in bad_cases.items():
        r = restore(client, data)
        assert r.status_code == 400, f"{label}: {r.status_code} {r.text}"
        assert isinstance(r.json()["detail"], str)
    assert client.get(f"/api/items/{it['id']}").status_code == 200


def test_restore_rejects_backup_from_a_newer_flipr(client, tmp_path):
    backup = client.get("/api/backup.zip").content
    with zipfile.ZipFile(io.BytesIO(backup)) as z:
        (tmp_path / "inventory.db").write_bytes(z.read("inventory.db"))
    conn = sqlite3.connect(tmp_path / "inventory.db")
    conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION + 1}")
    conn.commit()
    conn.close()
    r = restore(client, make_zip({"inventory.db": (tmp_path / "inventory.db").read_bytes()}))
    assert r.status_code == 400 and "newer" in r.json()["detail"]


def test_restore_upgrades_an_older_backup(client, tmp_path):
    backup = client.get("/api/backup.zip").content
    with zipfile.ZipFile(io.BytesIO(backup)) as z:
        (tmp_path / "inventory.db").write_bytes(z.read("inventory.db"))
    conn = sqlite3.connect(tmp_path / "inventory.db")
    conn.execute("DROP TABLE settings")                                   # what a v4 backup looks like
    conn.execute("PRAGMA user_version = 4")
    conn.commit()
    conn.close()
    r = restore(client, make_zip({"inventory.db": (tmp_path / "inventory.db").read_bytes()}))
    assert r.status_code == 200, r.text
    assert client.get("/api/meta").json()["settings"]["currency"]        # settings table is back, app works
    live = db.connect()
    assert live.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    live.close()


def test_a_restored_database_cannot_reach_files_outside_the_photos_folder(client, make_item, tmp_path):
    it = make_item(title="Photo row that points elsewhere")
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"NOT A PHOTO")
    with zipfile.ZipFile(io.BytesIO(client.get("/api/backup.zip").content)) as z:
        (tmp_path / "inventory.db").write_bytes(z.read("inventory.db"))
    conn = sqlite3.connect(tmp_path / "inventory.db")
    conn.execute("INSERT INTO photos (item_id, filename, thumb, is_cover) VALUES (?,?,?,1)", (it["id"], str(outside), str(outside)))
    conn.commit()
    conn.close()
    assert restore(client, make_zip({"inventory.db": (tmp_path / "inventory.db").read_bytes()})).status_code == 200
    assert client.get("/api/photos.zip", params={"ids": str(it["id"])}).status_code == 404      # nothing to download
    assert client.delete(f"/api/items/{it['id']}").status_code == 200
    assert outside.read_bytes() == b"NOT A PHOTO"                                               # and nothing deleted


def test_export_header_is_not_run_as_a_formula(client):
    field = client.post("/api/fields", json={"label": "=1+1", "type": "text"}).json()
    try:
        header = client.get("/api/export.csv").content.decode("utf-8-sig").splitlines()[0]
        assert header.split(",")[-1] == "'=1+1"
    finally:
        client.delete(f"/api/fields/{field['id']}")


def test_restore_requires_password(client, monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "s3cret")
    assert restore(client, b"x").status_code == 401


def test_restore_leaves_no_temp_folders_behind(client):
    assert restore(client, client.get("/api/backup.zip").content).status_code == 200
    assert not [n for n in os.listdir(db.DATA_DIR) if n.startswith("flipr-restore-")]


def test_data_info_counts_and_sizes(client, make_item):
    it = make_item(title="Count me")
    client.post(f"/api/items/{it['id']}/photos", files=[("files", ("a.jpg", jpeg(), "image/jpeg"))])
    d = client.get("/api/data-info").json()
    assert d["schema_version"] == db.SCHEMA_VERSION
    assert d["app_version"] == main.APP_VERSION
    assert d["items"] >= 1 and d["photos"] >= 1
    assert d["db_bytes"] > 0 and d["photo_bytes"] > 0


def test_backup_requires_password(client, monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "s3cret")
    assert client.get("/api/backup.zip").status_code == 401
    assert client.get("/api/backup.zip", auth=("anyone", "s3cret")).status_code == 200


def test_password_protects_everything_except_healthz(client, monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "s3cret")
    assert client.get("/api/meta").status_code == 401
    assert client.get("/healthz").status_code == 200
    assert client.get("/api/meta", auth=("anyone", "s3cret")).status_code == 200
    assert client.get("/api/meta", auth=("anyone", "wrong")).status_code == 401


def test_iphone_heic_photo_is_accepted(client, make_item):
    import pytest
    pillow_heif = pytest.importorskip("pillow_heif")
    pillow_heif.register_heif_opener()
    buf = io.BytesIO()
    Image.new("RGB", (80, 60), "blue").save(buf, "HEIF")
    it = make_item()
    r = client.post(f"/api/items/{it['id']}/photos", files=[("files", ("IMG_1.HEIC", buf.getvalue(), "image/heic"))])
    assert r.status_code == 200, r.text
    assert r.json()[0]["filename"].endswith(".jpg")           # stored as a normal JPEG


def test_a_new_field_can_go_to_all_categories_and_is_defined_once(client, meta):
    f = client.post("/api/fields", json={"label": "Color", "type": "text", "all_categories": True}).json()
    meta = client.get("/api/meta").json()
    assert sorted(f["category_ids"]) == sorted(c["id"] for c in meta["categories"])
    assert all(any(x["id"] == f["id"] for x in c["fields"]) for c in meta["categories"])
    assert client.post("/api/fields", json={"label": "color", "type": "text"}).status_code == 409   # same name = reuse


def test_removing_a_field_from_one_category_keeps_it_elsewhere(client):
    cats = client.get("/api/meta").json()["categories"][:2]
    f = client.post("/api/fields", json={"label": "Shelf", "type": "text", "category_ids": [c["id"] for c in cats]}).json()
    it = client.post("/api/items", json={"title": "x", "category_id": cats[0]["id"], "specs": {f["key"]: "A1"}}).json()
    assert client.delete(f"/api/categories/{cats[0]['id']}/fields/{f['id']}").status_code == 200
    assert client.get(f"/api/items/{it['id']}").json()["specs"] == {}
    lib = next(x for x in client.get("/api/meta").json()["fields"] if x["id"] == f["id"])
    assert lib["category_ids"] == [cats[1]["id"]]


def test_deleting_a_field_removes_it_everywhere(client):
    cat = client.get("/api/meta").json()["categories"][0]
    f = client.post("/api/fields", json={"label": "Temp", "type": "text", "all_categories": True}).json()
    it = client.post("/api/items", json={"title": "y", "category_id": cat["id"], "specs": {f["key"]: "v"}}).json()
    assert client.get(f"/api/fields/{f['id']}/usage").json() == {"items": 1}
    assert client.delete(f"/api/fields/{f['id']}").status_code == 200
    assert client.get(f"/api/items/{it['id']}").json()["specs"] == {}
    assert all(x["id"] != f["id"] for c in client.get("/api/meta").json()["categories"] for x in c["fields"])


def test_new_category_can_copy_another_categorys_fields(client):
    laptop = next(c for c in client.get("/api/meta").json()["categories"] if c["name"] == "Laptop")
    new = client.post("/api/categories", json={"name": "Tablet", "copy_from": laptop["id"]}).json()
    cat = next(c for c in client.get("/api/meta").json()["categories"] if c["id"] == new["id"])
    assert [f["id"] for f in cat["fields"]] == [f["id"] for f in laptop["fields"]]


def test_version_file_is_semver_and_reaches_the_api(client):
    import re
    assert re.fullmatch(r"\d+\.\d+\.\d+", main.APP_VERSION), main.APP_VERSION
    assert client.get("/openapi.json").json()["info"]["version"] == main.APP_VERSION


def test_restoring_an_old_backup_without_a_manifest_still_works(client):
    with zipfile.ZipFile(io.BytesIO(client.get("/api/backup.zip").content)) as z:
        old = make_zip({n: z.read(n) for n in z.namelist() if n != "manifest.json"})
    r = restore(client, old)
    assert r.status_code == 200 and r.json()["backup_app_version"] == ""


# ---------------------------------------------------------------- asset tags
def test_new_items_get_unique_increasing_asset_tags(client, make_item):
    a, b = make_item(title="Tag A"), make_item(title="Tag B")
    assert a["asset_tag"].startswith("FL-") and len(a["asset_tag"]) == 9
    assert int(b["asset_tag"][3:]) == int(a["asset_tag"][3:]) + 1


def test_asset_tag_is_never_reused_after_delete(client, make_item):
    last = make_item(title="Will be deleted")
    client.delete(f"/api/items/{last['id']}")
    after = make_item(title="Comes after")
    assert after["asset_tag"] != last["asset_tag"]
    assert int(after["asset_tag"][3:]) > int(last["asset_tag"][3:])


def test_asset_tag_cannot_be_changed_by_editing(client, make_item):
    it = make_item(title="Fixed tag")
    client.patch(f"/api/items/{it['id']}", json={"title": "Renamed", "asset_tag": "HACK-1"})
    assert client.get(f"/api/items/{it['id']}").json()["asset_tag"] == it["asset_tag"]


def test_supplied_asset_tag_is_kept_and_must_be_unique(client, laptop):
    ok = client.post("/api/items", json={"title": "Own tag", "category_id": laptop["id"], "asset_tag": "ATS-0042"})
    assert ok.status_code == 200 and ok.json()["asset_tag"] == "ATS-0042"
    clash = client.post("/api/items", json={"title": "Same tag", "category_id": laptop["id"], "asset_tag": "ats-0042"})
    assert clash.status_code == 409                                        # case does not matter
    assert client.post("/api/items", json={"title": "Spaces", "category_id": laptop["id"], "asset_tag": "a b"}).status_code == 422


def test_csv_export_has_asset_tag_and_import_can_map_it(client, laptop):
    it = client.post("/api/items", json={"title": "Export tag", "category_id": laptop["id"]}).json()
    export = client.get("/api/export.csv").content.decode("utf-8-sig")
    assert "Asset tag" in export.splitlines()[0] and it["asset_tag"] in export
    p = client.post("/api/import/preview", files={"file": ("e.csv", b"Asset tag,Title\nIMP-1,Imported with tag\n", "text/csv")}).json()
    assert p["suggested"] == ["asset_tag", "title"]
    r = client.post("/api/import", files={"file": ("e.csv", b"Asset tag,Title\nIMP-1,Imported with tag\nIMP-1,Same tag again\n", "text/csv")},
                    data={"mapping": json.dumps(p["suggested"]), "default_category_id": str(laptop["id"]), "dry_run": "0"}).json()
    assert r["imported"] == 1 and r["error_count"] == 1 and "already used" in r["errors"][0]["message"]


# ---------------------------------------------------------------- QR codes and tag lookup
def test_qr_endpoint_returns_a_scalable_svg(client):
    r = client.get("/api/qr.svg", params={"text": "http://flipr.local/#/tag/FL-000042"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert b"<svg" in r.content and b"viewBox" in r.content and b"width=" not in r.content.split(b">")[0]   # scales to its container
    assert client.get("/api/qr.svg", params={"text": ""}).status_code == 400
    assert client.get("/api/qr.svg", params={"text": "x" * 501}).status_code == 400


def test_qr_requires_password(client, monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "s3cret")
    assert client.get("/api/qr.svg", params={"text": "x"}).status_code == 401


def test_tag_lookup_finds_the_item_ignoring_case(client, make_item):
    it = make_item(title="Scan me")
    assert client.get(f"/api/tag/{it['asset_tag']}").json() == {"id": it["id"]}
    assert client.get(f"/api/tag/{it['asset_tag'].lower()}").json()["id"] == it["id"]
    assert client.get("/api/tag/FL-999999").status_code == 404


def test_tag_lookup_works_for_an_imported_tag_with_a_slash(client, make_item):
    it = make_item(asset_tag="PC/12")
    assert client.get("/api/tag/PC%2F12").json() == {"id": it["id"]}             # how the app asks for it


def test_public_url_setting_is_validated_and_trimmed(client):
    assert client.patch("/api/settings", json={"public_url": "https://flipr.example.com/"}).json()["public_url"] == "https://flipr.example.com"
    assert client.patch("/api/settings", json={"public_url": "ftp://nope"}).status_code == 422
    assert client.patch("/api/settings", json={"public_url": "http://a b"}).status_code == 422
    assert client.patch("/api/settings", json={"public_url": ""}).json()["public_url"] == ""      # empty = use the browser's address


# ---------------------------------------------------------------- other web pages can't change data
def test_changes_from_another_site_are_refused(client, make_item):
    item = make_item(title="Still here")
    backup = client.get("/api/backup.zip").content
    others = [{"Origin": "https://evil.example"}, {"Origin": "null"}, {"Origin": "http://testserver:9999"},
              {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site", "Origin": "http://testserver"}]
    for headers in others:
        r = client.post("/api/restore", files={"file": ("b.zip", backup, "application/zip")}, headers=headers)
        assert r.status_code == 403 and "another address" in r.json()["detail"], headers
        assert client.delete(f"/api/items/{item['id']}", headers=headers).status_code == 403
    assert client.get(f"/api/items/{item['id']}").json()["title"] == "Still here"


def test_flipr_itself_and_scripts_can_still_change_data(client, make_item):
    item = make_item()
    url = f"/api/items/{item['id']}"
    for headers in ({}, {"Origin": "http://testserver"}, {"Sec-Fetch-Site": "same-origin", "Origin": "https://flipr.example"},
                    {"Origin": "https://flipr.example", "Host": "flipr.example"}):       # the last two: behind an https proxy
        assert client.patch(url, json={"notes": "ok"}, headers=headers).status_code == 200, headers
    assert client.get("/", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 200  # a link or QR code to Flipr still opens it


# ---------------------------------------------------------------- photo download
def _add_photos(client, item_id, *colors):
    import io
    from PIL import Image
    for color in colors:
        buf = io.BytesIO()
        Image.new("RGB", (30, 20), color).save(buf, "PNG")
        r = client.post(f"/api/items/{item_id}/photos", files={"files": (f"{color}.png", buf.getvalue(), "image/png")})
        assert r.status_code == 200, r.text
    return client.get(f"/api/items/{item_id}").json()["photos"]


def _zip(response):
    import io
    import zipfile
    assert response.status_code == 200, response.text
    z = zipfile.ZipFile(io.BytesIO(response.content))
    return {n: z.read(n) for n in z.namelist()}


def test_photos_of_one_item_download_with_the_cover_first(client, make_item):
    item = make_item(title="Camera shy")
    photos = _add_photos(client, item["id"], "red", "green", "blue")
    client.post(f"/api/photos/{photos[2]['id']}/cover")
    r = client.get("/api/photos.zip", params={"ids": str(item["id"])})
    tag = item["asset_tag"]
    assert f'filename="{tag}-photos.zip"' in r.headers["content-disposition"]
    files = _zip(r)
    assert list(files) == [f"{tag}-1.jpg", f"{tag}-2.jpg", f"{tag}-3.jpg"]                # no folder, no thumbnails
    full = lambda p: client.get(f"/photos/{p['filename']}").content
    assert list(files.values()) == [full(photos[2]), full(photos[0]), full(photos[1])]    # the full size photos, untouched


def test_photos_of_several_items_get_a_folder_each(client, make_item):
    a, b, bare = make_item(title='Dell 14" 16GB/512GB: "A" grade...'), make_item(title="../../etc"), make_item(title="No photos")
    _add_photos(client, a["id"], "red", "green")
    _add_photos(client, b["id"], "blue")
    ids = f"{b['id']},{a['id']},{b['id']},{bare['id']},999999,x"                          # twice, without photos, deleted, nonsense
    names = list(_zip(client.get("/api/photos.zip", params={"ids": ids})))
    folder = f"{a['asset_tag']} Dell 14 16GB 512GB A grade"
    assert names == [f"{b['asset_tag']} etc/{b['asset_tag']}-1.jpg", f"{folder}/{a['asset_tag']}-1.jpg", f"{folder}/{a['asset_tag']}-2.jpg"]   # a title can't break out of its folder


def test_a_tag_with_a_slash_does_not_make_folders_in_the_photo_zip(client, make_item):
    item = make_item(title="Old tag", asset_tag="IT/00:7")
    _add_photos(client, item["id"], "red")
    r = client.get("/api/photos.zip", params={"ids": str(item["id"])})
    assert list(_zip(r)) == ["IT_00_7-1.jpg"]
    assert 'filename="IT_00_7-photos.zip"' in r.headers["content-disposition"]


def test_a_tag_of_dots_does_not_leave_the_photo_zip_folder(client, make_item):
    a, b = make_item(title="...", asset_tag=".."), make_item(title="b", asset_tag="dots-other")
    for item in (a, b):
        _add_photos(client, item["id"], "red")
    names = _zip(client.get("/api/photos.zip", params={"ids": f"{a['id']},{b['id']}"}))
    assert len(list(names)) == 2 and not any(part in (".", "..") for n in names for part in n.split("/"))


def test_comment_blocks_are_not_kept_in_photos():
    for fmt in ("JPEG", "GIF"):
        buf = io.BytesIO()
        Image.new("RGB", (60, 40), "red").save(buf, fmt, comment=b"private note")
        assert b"private note" in buf.getvalue()
        assert all(b"private note" not in out for out in main.process_image(buf.getvalue()))


def test_a_damaged_backup_is_refused_with_a_reason(client, make_item):
    make_item()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:                       # stored, so the changed byte below only breaks the checksum
        z.writestr("inventory.db", b"A" * 100)
    before = len(client.get("/api/items").json())
    r = client.post("/api/restore", files={"file": ("b.zip", buf.getvalue().replace(b"AAAA", b"ABAA", 1), "application/zip")})
    assert r.status_code == 400 and "damaged" in r.json()["detail"]
    assert len(client.get("/api/items").json()) == before


def test_a_damaged_manifest_does_not_stop_a_restore(client, make_item):
    make_item()
    with zipfile.ZipFile(io.BytesIO(client.get("/api/backup.zip").content)) as z:
        database = z.read("inventory.db")
    data = make_zip({"manifest.json": b"M" * 50, "inventory.db": database})      # stored, so the changed byte breaks the checksum
    r = restore(client, data.replace(b"MMMM", b"MXMM", 1))
    assert r.status_code == 200 and r.json()["backup_app_version"] == ""


def test_folder_names_are_cut_after_a_whole_word():
    import main
    assert main.safe_name("a" * 57 + " bcd efg") == "a" * 57
    assert main.safe_name("a" * 57 + " bc efg") == "a" * 57 + " bc"                       # exactly 60 fits
    assert main.safe_name("x" * 80) == "x" * 60 and main.safe_name(" ... ") == ""


def test_photo_download_without_photos_or_password_is_refused(client, make_item, monkeypatch):
    item = make_item()
    assert client.get("/api/photos.zip", params={"ids": str(item["id"])}).status_code == 404
    assert client.get("/api/photos.zip", params={"ids": ""}).status_code == 404
    monkeypatch.setenv("APP_PASSWORD", "s3cret")
    assert client.get("/api/photos.zip", params={"ids": str(item["id"])}).status_code == 401


# ---------------------------------------------------------------- auto save
def test_saving_one_field_leaves_the_others_alone(client, make_item):
    """Auto save sends only what you changed, so two devices can edit different fields of the same item."""
    before = make_item(title="Two devices", serial="AS-1", cost=100, asking_price=300, location="A1", notes="old")
    client.patch(f"/api/items/{before['id']}", json={"location": "B2"})
    after = client.patch(f"/api/items/{before['id']}", json={"asking_price": "275.50"}).json()
    changed = {k for k in before if k not in ("updated_at", "same_model") and before[k] != after[k]}
    assert changed == {"location", "asking_price"} and (after["location"], after["asking_price"]) == ("B2", 275.5)
    assert client.patch(f"/api/items/{before['id']}", json={"cost": ""}).json()["cost"] is None          # emptying a field is a change too
    assert client.patch(f"/api/items/{before['id']}", json={"title": " "}).status_code == 422


# ---------------------------------------------------------------- other costs
def test_other_costs_count_in_the_profit_and_the_money_tied_up(client, make_item):
    before = client.get("/api/dashboard").json()["stock"]["cost"]
    item = make_item(cost=150, other_cost="60.50")
    assert (item["cost"], item["other_cost"], item["total_cost"]) == (150, 60.5, 210.5)
    assert round(client.get("/api/dashboard").json()["stock"]["cost"] - before, 2) == 210.5
    sold = client.post(f"/api/items/{item['id']}/sales", json={"quantity": 1, "sold_price": 300}).json()
    assert (sold["sales"][0]["cost_basis"], sold["sales"][0]["profit"], sold["profit_total"]) == (210.5, 89.5, 89.5)
    lot = make_item(quantity=4, cost=10, other_cost=1)                                    # per piece, like the cost
    assert client.post(f"/api/items/{lot['id']}/sales", json={"quantity": 3, "sold_price": 60}).json()["sales"][0]["profit"] == 27


def test_other_costs_alone_still_count_as_no_cost_entered(client, make_item):
    item = make_item(cost=None, other_cost=20)
    assert item["total_cost"] == 20 and make_item(cost=None)["total_cost"] is None
    before = client.get("/api/dashboard").json()["missing_cost"]
    assert client.post(f"/api/items/{item['id']}/sales", json={"quantity": 1, "sold_price": 100}).json()["missing_cost"] is True
    assert client.get("/api/dashboard").json()["missing_cost"] == before + 1


def test_other_costs_in_copies_bulk_and_csv(client, make_item):
    src = make_item(title="Battery swapped", serial="OC-0", cost=100, other_cost=60)
    plain, mine = (client.post(f"/api/items/{src['id']}/copies", json=body).json()["ids"][0]
                   for body in ({"serials": ["OC-1"]}, {"serials": ["OC-2"], "other_cost": 5}))
    assert client.get(f"/api/items/{plain}").json()["other_cost"] is None                 # the new battery is not in the next laptop
    assert client.get(f"/api/items/{mine}").json()["other_cost"] == 5
    client.post("/api/items/bulk", json={"ids": [plain, mine], "other_cost": 7.25})
    assert client.get(f"/api/items/{plain}").json()["total_cost"] == 107.25
    p = client.post("/api/import/preview", files={"file": ("e.csv", client.get("/api/export.csv").content, "text/csv")}).json()
    assert p["suggested"][p["headers"].index("Other costs each")] == "other_cost"


# ---------------------------------------------------------------- quick buttons: end a listing, mark a sale as shipped
def _list_it(client, item, meta, price):
    r = client.post(f"/api/items/{item['id']}/listings", json={"platform_id": meta["platforms"][0]["id"], "price": price})
    assert r.status_code == 200, r.text
    return client.get(f"/api/items/{item['id']}").json()


def test_dashboard_shows_what_is_listed_now(client, make_item, meta):
    start = client.get("/api/dashboard").json()
    def change():                                                                         # (listed items, their value, value of all stock) since the start
        d = client.get("/api/dashboard").json()
        return (d["listed"]["count"] - start["listed"]["count"], round(d["listed"]["value"] - start["listed"]["value"], 2),
                round(d["stock"]["asking"] - start["stock"]["asking"], 2))
    item = make_item(asking_price=399)
    assert change() == (0, 0, 399)                                                        # in stock, not listed
    two = _list_it(client, _list_it(client, item, meta, 390), meta, 370.5)["listings"]
    assert change() == (1, 370.5, 399)                                                    # on two sites: counted once, at the lowest price
    client.patch(f"/api/listings/{two[1]['id']}", json={"active": False})
    assert change() == (1, 390, 399)                                                      # an ended listing does not count
    client.patch(f"/api/listings/{two[0]['id']}", json={"price": None})
    assert change() == (1, 399, 399)                                                      # no price on the listing: the asking price
    lot = _list_it(client, make_item(quantity=5, asking_price=20), meta, 15)
    client.post(f"/api/items/{lot['id']}/sales", json={"quantity": 2, "sold_price": 30})
    assert change() == (2, 399 + 3 * 15, 399 + 3 * 20)                                    # only the pieces that are left
    client.post(f"/api/items/{item['id']}/sales", json={"quantity": 1, "sold_price": 380})
    assert change() == (1, 45, 60)                                                        # sold: out of both
    _list_it(client, make_item(asking_price=None), meta, None)
    assert change() == (2, 45, 60)                                                        # no price anywhere: counts as 0


def test_ending_and_restarting_listings_moves_the_status_along(client, make_item, meta):
    item = _list_it(client, _list_it(client, make_item(), meta, 200), meta, 210)
    a, b = item["listings"]
    now = lambda: client.get(f"/api/items/{item['id']}").json()
    client.patch(f"/api/listings/{a['id']}", json={"price": 180, "url": "https://ebay.ca/1"})
    assert (now()["listings"][0]["price"], now()["listings"][0]["url"], now()["listings"][0]["active"], now()["status"]) == (180, "https://ebay.ca/1", 1, "listed")
    client.patch(f"/api/listings/{a['id']}", json={"active": False})
    assert now()["status"] == "listed" and [l["active"] for l in now()["listings"]] == [0, 1]    # the other one still runs
    client.patch(f"/api/listings/{b['id']}", json={"active": False})
    assert now()["status"] == "ready"
    client.patch(f"/api/listings/{a['id']}", json={"active": True})
    assert now()["status"] == "listed"
    client.delete(f"/api/listings/{a['id']}")
    assert now()["status"] == "ready"


def test_a_listing_you_ended_stays_ended_after_undoing_a_sale(client, make_item, meta):
    item = _list_it(client, _list_it(client, make_item(), meta, 200), meta, 210)
    client.patch(f"/api/listings/{item['listings'][0]['id']}", json={"active": False})
    sold = client.post(f"/api/items/{item['id']}/sales", json={"quantity": 1, "sold_price": 200}).json()
    assert [l["active"] for l in sold["listings"]] == [0, 0]                              # sold: nothing is for sale any more
    back = client.delete(f"/api/sales/{sold['sales'][0]['id']}").json()
    assert [l["active"] for l in back["listings"]] == [0, 1] and back["status"] == "listed"


def test_mark_shipped_changes_nothing_else(client, make_item):
    item = make_item()
    sold = client.post(f"/api/items/{item['id']}/sales", json={"quantity": 1, "sold_price": 100, "fee_amount": 7.77, "sold_at": "2026-12-01"}).json()
    r = client.patch(f"/api/sales/{sold['sales'][0]['id']}", json={"shipped": True}).json()
    assert r["status"] == "shipped" and r["sales"][0] == {**sold["sales"][0], "shipped": True}
    assert client.patch("/api/sales/999999", json={"shipped": True}).status_code == 404


def test_the_condition_list_keeps_its_name(client, make_item):
    lst = next(x for x in client.get("/api/meta").json()["lists"] if x["name"] == "Condition")
    item = make_item(condition_id=lst["options"][0]["id"])
    assert client.patch(f"/api/lists/{lst['id']}", json={"name": "Grade"}).status_code == 409
    assert client.delete(f"/api/lists/{lst['id']}").status_code == 409
    assert client.patch(f"/api/lists/{lst['id']}", json={"manual": True}).status_code == 200      # its other settings can change
    assert client.patch(f"/api/items/{item['id']}", json={"notes": "still saves"}).status_code == 200


# ---------------------------------------------------------------- review of 2026-12-27 (v2.4.2)
def option(client, name, value):
    lst = next(l for l in client.get("/api/meta").json()["lists"] if l["name"] == name)
    return client.post(f"/api/lists/{lst['id']}/options", json={"value": value}).json()["id"]


def test_only_the_specs_that_are_sent_change(client, make_item, laptop):
    ram = next(f["key"] for f in laptop["fields"] if f["label"] == "RAM")
    it = make_item(specs={ram: option(client, "RAM size", "16GB"), "model": "Latitude"})
    gb32 = option(client, "RAM size", "32GB")
    client.patch(f"/api/items/{it['id']}", json={"specs": {ram: gb32}})                    # the PC
    got = client.patch(f"/api/items/{it['id']}", json={"specs": {"model": "Latitude 7440"}}).json()      # an older page on the phone
    assert got["specs"] == {ram: gb32, "model": "Latitude 7440"}
    assert client.patch(f"/api/items/{it['id']}", json={"specs": {ram: None}}).json()["specs"] == {"model": "Latitude 7440"}
    assert client.patch(f"/api/items/{it['id']}", json={"title": "New title"}).json()["specs"] == {"model": "Latitude 7440"}


def test_a_merged_away_choice_is_refused_instead_of_emptying_the_field(client, make_item, laptop):
    old, new = option(client, "Brand", "Old Brand Co"), option(client, "Brand", "New Brand Co")
    it = make_item(specs={"brand": old})
    assert client.post(f"/api/options/{old}/merge", json={"into_id": new}).status_code == 200
    r = client.patch(f"/api/items/{it['id']}", json={"specs": {"brand": old}})
    assert r.status_code == 400 and "no longer exists" in r.json()["detail"]
    assert client.get(f"/api/items/{it['id']}").json()["specs"] == {"brand": new}
    assert client.patch(f"/api/items/{it['id']}", json={"specs": {"brand": {"a": 1}}}).status_code == 400


def test_nan_and_infinity_are_refused(client, make_item, laptop):
    number = next(f["key"] for f in laptop["fields"] if f["type"] == "number")
    it = make_item()
    for bad in ("nan", "inf", "-Infinity"):
        assert client.patch(f"/api/items/{it['id']}", json={"specs": {number: bad}}).status_code == 400
        assert client.patch(f"/api/items/{it['id']}", json={"cost": bad}).status_code == 422
        assert client.post(f"/api/items/{it['id']}/sales", json={"sold_price": 1, "fee_pct": bad}).status_code == 422
    assert client.get("/api/items").status_code == 200


def test_two_sales_at_the_same_moment_cannot_both_take_the_last_piece(client, make_item):
    import threading
    for _ in range(5):
        it, codes, start = make_item(), [], threading.Barrier(6)

        def sell():
            start.wait()
            codes.append(client.post(f"/api/items/{it['id']}/sales", json={"sold_price": 10}).status_code)
        threads = [threading.Thread(target=sell) for _ in range(6)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert sorted(codes) == [200] + [400] * 5
        assert client.get(f"/api/items/{it['id']}").json()["remaining"] == 0


def test_items_added_at_the_same_moment_get_their_own_asset_tag(client, laptop):
    import threading
    got, start = [], threading.Barrier(8)

    def add():
        start.wait()
        got.append(client.post("/api/items", json={"title": "Race", "category_id": laptop["id"]}))
    threads = [threading.Thread(target=add) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert [r.status_code for r in got] == [200] * 8 and len({r.json()["asset_tag"] for r in got}) == 8


def test_editing_a_sale_without_a_date_keeps_its_date(client, make_item):
    it = make_item()
    sale = client.post(f"/api/items/{it['id']}/sales", json={"sold_price": 100, "sold_at": "2026-03-04"}).json()["sales"][0]
    got = client.put(f"/api/sales/{sale['id']}", json={"sold_price": 90, "sold_at": ""}).json()["sales"][0]
    assert got["sold_at"] == "2026-03-04" and got["sold_price"] == 90


def test_this_month_leaves_out_a_sale_dated_next_month(client, make_item):
    before = client.get("/api/dashboard").json()["month"]["count"]
    client.post(f"/api/items/{make_item()['id']}/sales", json={"sold_price": 1, "sold_at": (date.today().replace(day=28) + timedelta(days=7)).isoformat()})
    assert client.get("/api/dashboard").json()["month"]["count"] == before
    client.post(f"/api/items/{make_item()['id']}/sales", json={"sold_price": 1})
    assert client.get("/api/dashboard").json()["month"]["count"] == before + 1


def test_export_has_the_shipping_paid_by_the_buyer(client, make_item):
    import csv
    it = make_item(title="Shipped export")
    client.post(f"/api/items/{it['id']}/sales", json={"sold_price": 100, "shipping_charged": 15, "shipping_cost": 12, "fee_amount": 5})
    row = next(r for r in csv.DictReader(io.StringIO(client.get("/api/export.csv").content.decode("utf-8-sig"))) if r["Title"] == "Shipped export")
    paid = [float(row[c]) for c in ("Total sold", "Shipping paid by buyer", "Fees", "Shipping cost", "Cost each", "Profit")]
    assert paid[0] + paid[1] - paid[2] - paid[3] - paid[4] == paid[5]                       # the row adds up now


def test_a_failed_restore_puts_the_photos_back(client, make_item, monkeypatch):
    it = make_item()
    client.post(f"/api/items/{it['id']}/photos", files={"files": ("a.jpg", jpeg(), "image/jpeg")})
    backup, before = client.get("/api/backup.zip").content, sorted(os.listdir(db.PHOTO_DIR))
    real, calls = os.rename, []

    def rename(a, b):
        if b == db.PHOTO_DIR:
            calls.append(a)
        if b == db.PHOTO_DIR and len(calls) == 1:                  # today's photos are out of the way, the ones from the backup can't be put in place
            raise OSError("disk error")
        real(a, b)
    monkeypatch.setattr(main.os, "rename", rename)
    try:
        client.post("/api/restore", files={"file": ("b.zip", backup, "application/zip")})
    except OSError:
        pass
    monkeypatch.setattr(main.os, "rename", real)
    assert len(calls) == 2 and sorted(os.listdir(db.PHOTO_DIR)) == before
    assert client.get(f"/api/items/{it['id']}").status_code == 200


# ---------------------------------------------------------------- listing notes and internal notes
def test_listing_text_has_listing_notes_but_never_internal_notes(client, make_item):
    it = make_item(title="Two notes", notes="paid too much", listing_notes="Small scratch on the lid")
    text = client.get(f"/api/items/{it['id']}/listing-text").json()
    assert text["body"].endswith("Small scratch on the lid") and "paid too much" not in str(text)
    client.patch(f"/api/items/{it['id']}", json={"listing_notes": None})
    after = client.get(f"/api/items/{it['id']}").json()
    assert (after["notes"], after["listing_notes"]) == ("paid too much", None)
    assert "paid too much" not in str(client.get(f"/api/items/{it['id']}/listing-text").json())


def test_both_notes_survive_csv_export_and_import(client, make_item):
    make_item(title="Notes in CSV", notes="inside", listing_notes="outside")
    p = client.post("/api/import/preview", files={"file": ("e.csv", client.get("/api/export.csv").content, "text/csv")}).json()
    target = dict(zip(p["headers"], p["suggested"]))
    assert (target["Internal notes"], target["Listing notes"]) == ("notes", "listing_notes")
    data = b"Title,Notes,Listing notes\nOld tracker row,private,public\n"
    p = client.post("/api/import/preview", files={"file": ("o.csv", data, "text/csv")}).json()
    assert p["suggested"] == ["title", "notes", "listing_notes"]
    cat = client.get("/api/meta").json()["categories"][0]["id"]
    r = client.post("/api/import", files={"file": ("o.csv", data, "text/csv")},
                    data={"mapping": json.dumps(p["suggested"]), "default_category_id": str(cat), "dry_run": "0"}).json()
    assert r["imported"] == 1
    new = next(i for i in client.get("/api/items").json() if i["title"] == "Old tracker row")
    assert (new["notes"], new["listing_notes"]) == ("private", "public")
