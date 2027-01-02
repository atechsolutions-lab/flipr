"""Flipr - resale inventory tracker. FastAPI JSON API + static single-page UI.

Run:  uvicorn main:app --host 0.0.0.0 --port 8000
Optional: set APP_PASSWORD to require a login (HTTP basic auth, any username).

Money: stored as integer cents in the database, sent/received as dollars in the API (see money.py).
Stock: laptops are one item each (category track_units = 1). Other items have a `quantity`; every sale takes some, remaining = quantity - sold.
"""
import csv
import io
import json
import math
import mimetypes
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import uuid
import zipfile
import zlib
from base64 import b64decode
from datetime import date, datetime, timezone
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from PIL import Image, ImageOps
from pydantic import ValidationError
import segno

import csv_import as ci
import db
import schemas as sc
from money import percent_of, to_cents, to_dollars

try:                                    # iPhone HEIC photos (optional dependency)
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass

mimetypes.add_type("application/manifest+json", ".webmanifest")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MAX_UPLOAD_BYTES = int(os.environ.get("MAX_UPLOAD_MB", "25")) * 1024 * 1024
OPEN_STATUSES = ("acquired", "ready", "listed")      # "in stock"

def read_version():
    """The app version lives in the VERSION file (one line, MAJOR.MINOR.PATCH); bump it there for each release."""
    try:
        with open(os.path.join(BASE_DIR, "VERSION")) as fh:
            return fh.read().strip() or "unknown"
    except OSError:
        return "unknown"


APP_VERSION = read_version()

app = FastAPI(title="Flipr", version=APP_VERSION)
db.init_db()


# ------------------------------------------------------------------ auth
@app.middleware("http")
async def basic_auth(request: Request, call_next):
    password = os.environ.get("APP_PASSWORD")
    if password and request.url.path != "/healthz":
        ok = False
        header = request.headers.get("authorization", "")
        if header.lower().startswith("basic "):
            try:
                supplied = b64decode(header[6:]).decode().partition(":")[2]
                ok = secrets.compare_digest(supplied.encode(), password.encode())
            except Exception:
                ok = False
        if not ok:
            return Response("Login required", status_code=401,
                            headers={"WWW-Authenticate": 'Basic realm="Flipr"'})
    return await call_next(request)


def from_another_site(request):
    """True when a web page on another address sent this request. Browsers add these headers by themselves and a page can't
    change them; scripts and curl send neither, so they keep working."""
    site = request.headers.get("sec-fetch-site")           # https pages and localhost
    if site:
        return site not in ("same-origin", "none")
    origin = request.headers.get("origin")                 # plain http pages and older browsers
    return bool(origin) and urlsplit(origin).netloc.lower() != request.headers.get("host", "").lower()


@app.middleware("http")
async def block_other_sites(request: Request, call_next):
    """Without this, any web page open in your browser could post a restore or an import to Flipr behind your back."""
    if request.method not in ("GET", "HEAD", "OPTIONS") and from_another_site(request):
        return JSONResponse({"detail": "Refused: this request came from a web page on another address. "
                                       "Behind a reverse proxy? It must pass on the Host header, including the port."}, status_code=403)
    return await call_next(request)


@app.get("/healthz")
def healthz():
    return {"ok": True}


# ------------------------------------------------------------------ helpers
def rows(conn, sql, args=()):
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def one(conn, sql, args=()):
    r = conn.execute(sql, args).fetchone()
    return dict(r) if r else None


def need(conn, sql, args, what):
    r = one(conn, sql, args)
    if not r:
        raise HTTPException(404, f"{what} not found")
    return r


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")


def platform_out(p):
    # uses = listings + sales that point at this platform (only filled in by /api/meta)
    return {"id": p["id"], "name": p["name"], "fee_pct": p["fee_pct"], "fee_fixed": to_dollars(p["fee_fixed_cents"]),
            "archived": bool(p["archived"]), "uses": p.get("uses", 0)}


def check_platform_open(conn, platform_id, keep_id=None):
    """A new listing or sale cannot use an archived platform (an existing sale may keep the one it already has)."""
    p = need(conn, "SELECT id, name, archived FROM platforms WHERE id=?", (platform_id,), "Platform")
    if p["archived"] and platform_id != keep_id:
        raise HTTPException(409, f"{p['name']} is archived. Restore it in Settings first.")


# ------------------------------------------------------------------ general settings (Settings > General)
SETTING_DEFAULTS = {"default_status": "acquired", "default_platform_id": None, "currency": "CAD", "stale_days": 60, "public_url": ""}


def get_settings(conn):
    """Built-in defaults overlaid with whatever was saved. Values are stored as JSON text."""
    saved = {r["key"]: json.loads(r["value"]) for r in rows(conn, "SELECT key, value FROM settings")}
    s = {k: saved.get(k, default) for k, default in SETTING_DEFAULTS.items()}
    # a default platform that was archived or deleted since is simply no default any more
    if s["default_platform_id"] is not None and not one(conn, "SELECT id FROM platforms WHERE id=? AND archived=0", (s["default_platform_id"],)):
        s["default_platform_id"] = None
    return s


# ------------------------------------------------------------------ meta (everything the UI needs to boot)
def get_lists(conn):
    lists = rows(conn, "SELECT * FROM lists ORDER BY name")
    options = rows(conn, "SELECT * FROM list_options ORDER BY sort, id")
    for lst in lists:
        lst["options"] = [o for o in options if o["list_id"] == lst["id"]]
    return lists


CAT_FIELDS_SQL = ("SELECT cf.category_id, cf.in_title, cf.sort, f.id, f.key, f.label, f.type, f.list_id "
                  "FROM category_fields cf JOIN fields f ON f.id = cf.field_id")


def get_categories(conn):
    cats = rows(conn, "SELECT * FROM categories ORDER BY sort, name")
    fields = rows(conn, CAT_FIELDS_SQL + " ORDER BY cf.sort, f.id")
    for c in cats:
        c["fields"] = [f for f in fields if f["category_id"] == c["id"]]
    return cats


def get_fields(conn):
    """The shared field library, each field with the categories that use it."""
    out = rows(conn, "SELECT * FROM fields ORDER BY label COLLATE NOCASE")
    links = rows(conn, "SELECT category_id, field_id FROM category_fields")
    for f in out:
        f["category_ids"] = [l["category_id"] for l in links if l["field_id"] == f["id"]]
    return out


@app.get("/api/meta")
def meta():
    with db.session() as conn:
        return {
            "statuses": db.STATUSES,
            "manual_statuses": db.MANUAL_STATUSES,
            "field_types": db.FIELD_TYPES,
            "categories": get_categories(conn),
            "fields": get_fields(conn),
            "lists": get_lists(conn),
            "settings": get_settings(conn),
            "platforms": [platform_out(p) for p in rows(conn, """SELECT p.*,
                (SELECT COUNT(*) FROM listings WHERE platform_id = p.id) + (SELECT COUNT(*) FROM sales WHERE platform_id = p.id) AS uses
                FROM platforms p ORDER BY p.id""")],
        }


# ------------------------------------------------------------------ lists + dropdown options
def is_condition_list(name):
    """An item's condition comes from the list with this name, so that list can't be renamed or deleted."""
    return name.strip().lower() == "condition"


@app.post("/api/lists")
def create_list(body: sc.ListCreate):
    with db.session(write=True) as conn:
        if one(conn, "SELECT id FROM lists WHERE name=?", (body.name,)):
            raise HTTPException(409, "A list with that name already exists")
        cur = conn.execute("INSERT INTO lists (name, manual) VALUES (?,?)", (body.name, 1 if body.manual else 0))
        return one(conn, "SELECT * FROM lists WHERE id=?", (cur.lastrowid,))


@app.patch("/api/lists/{list_id}")
def update_list(list_id: int, body: sc.ListUpdate):
    with db.session(write=True) as conn:
        row = need(conn, "SELECT name FROM lists WHERE id=?", (list_id,), "List")
        if body.name is not None:
            if is_condition_list(row["name"]) and not is_condition_list(body.name):
                raise HTTPException(409, "Every item uses this list for its condition, so it keeps the name Condition.")
            if one(conn, "SELECT id FROM lists WHERE name=? AND id<>?", (body.name, list_id)):
                raise HTTPException(409, "A list with that name already exists")
            conn.execute("UPDATE lists SET name=? WHERE id=?", (body.name, list_id))
        if body.manual is not None:
            conn.execute("UPDATE lists SET manual=? WHERE id=?", (1 if body.manual else 0, list_id))
        return one(conn, "SELECT * FROM lists WHERE id=?", (list_id,))


@app.delete("/api/lists/{list_id}")
def delete_list(list_id: int):
    with db.session(write=True) as conn:
        row = one(conn, "SELECT name FROM lists WHERE id=?", (list_id,))
        if row and is_condition_list(row["name"]):
            raise HTTPException(409, "Every item uses this list for its condition, so it can't be deleted.")
        if one(conn, "SELECT id FROM fields WHERE list_id=?", (list_id,)):
            raise HTTPException(409, "This list is used by a field. Delete or change that field first.")
        conn.execute("DELETE FROM lists WHERE id=?", (list_id,))
        return {"ok": True}


@app.post("/api/lists/{list_id}/options")
def add_option(list_id: int, body: sc.OptionIn):
    """Add an option on the fly. If it already exists (any case) return the existing one."""
    with db.session(write=True) as conn:
        need(conn, "SELECT id FROM lists WHERE id=?", (list_id,), "List")
        existing = one(conn, "SELECT * FROM list_options WHERE list_id=? AND value=?", (list_id, body.value))
        if existing:
            if existing["archived"]:
                conn.execute("UPDATE list_options SET archived=0 WHERE id=?", (existing["id"],))
                existing["archived"] = 0
            return existing
        last = conn.execute("SELECT COALESCE(MAX(sort), -1) FROM list_options WHERE list_id=?", (list_id,)).fetchone()[0]
        cur = conn.execute("INSERT INTO list_options (list_id, value, sort) VALUES (?,?,?)", (list_id, body.value, last + 1))
        return one(conn, "SELECT * FROM list_options WHERE id=?", (cur.lastrowid,))


def option_refs(conn):
    """{option_id: number of items using it}, counting dropdown specs and conditions."""
    field_lists = {(f["category_id"], f["key"]) for f in
                   rows(conn, CAT_FIELDS_SQL + " WHERE f.type='dropdown'")}
    usage = {}
    for item in rows(conn, "SELECT id, category_id, condition_id, specs FROM items"):
        used = {value for key, value in json.loads(item["specs"] or "{}").items()
                if (item["category_id"], key) in field_lists and isinstance(value, int) and not isinstance(value, bool)}
        if item["condition_id"]:
            used.add(item["condition_id"])
        for option_id in used:
            usage[option_id] = usage.get(option_id, 0) + 1
    return usage


@app.get("/api/options/usage")
def options_usage():
    with db.session() as conn:
        return option_refs(conn)


@app.patch("/api/options/{option_id}")
def update_option(option_id: int, body: sc.OptionUpdate):
    with db.session(write=True) as conn:
        opt = need(conn, "SELECT * FROM list_options WHERE id=?", (option_id,), "Option")
        if body.value is not None:
            if one(conn, "SELECT id FROM list_options WHERE list_id=? AND value=? AND id<>?", (opt["list_id"], body.value, option_id)):
                raise HTTPException(409, "That option already exists - use Merge instead.")
            conn.execute("UPDATE list_options SET value=? WHERE id=?", (body.value, option_id))
        if body.archived is not None:
            conn.execute("UPDATE list_options SET archived=? WHERE id=?", (1 if body.archived else 0, option_id))
        return one(conn, "SELECT * FROM list_options WHERE id=?", (option_id,))


@app.delete("/api/options/{option_id}")
def delete_option(option_id: int):
    with db.session(write=True) as conn:
        need(conn, "SELECT id FROM list_options WHERE id=?", (option_id,), "Option")
        if option_refs(conn).get(option_id):
            raise HTTPException(409, "This option is used by items. Archive it or merge it into another option.")
        conn.execute("DELETE FROM list_options WHERE id=?", (option_id,))
        return {"ok": True}


@app.post("/api/options/{option_id}/merge")
def merge_option(option_id: int, body: sc.MergeIn):
    """Re-point every item from this option to another option in the same list, then delete it."""
    with db.session(write=True) as conn:
        src = need(conn, "SELECT * FROM list_options WHERE id=?", (option_id,), "Option")
        dst = need(conn, "SELECT * FROM list_options WHERE id=?", (body.into_id,), "Target option")
        if src["list_id"] != dst["list_id"] or src["id"] == dst["id"]:
            raise HTTPException(400, "Pick a different option from the same list")
        field_keys = {(f["category_id"], f["key"]) for f in rows(
            conn, CAT_FIELDS_SQL + " WHERE f.type='dropdown' AND f.list_id=?", (src["list_id"],))}
        conn.execute("UPDATE items SET condition_id=? WHERE condition_id=?", (dst["id"], src["id"]))
        for item in rows(conn, "SELECT id, category_id, specs FROM items"):
            specs = json.loads(item["specs"] or "{}")
            hits = [key for key, value in specs.items() if (item["category_id"], key) in field_keys and value == src["id"]]
            if hits:
                specs.update({key: dst["id"] for key in hits})
                conn.execute("UPDATE items SET specs=? WHERE id=?", (json.dumps(specs), item["id"]))
        conn.execute("DELETE FROM list_options WHERE id=?", (src["id"],))
        return {"ok": True}


@app.post("/api/lists/{list_id}/options/reorder")
def reorder_options(list_id: int, body: sc.ReorderIn):
    with db.session(write=True) as conn:
        for n, oid in enumerate(body.ids):
            conn.execute("UPDATE list_options SET sort=? WHERE id=? AND list_id=?", (n, oid, list_id))
        return {"ok": True}


# ------------------------------------------------------------------ categories + their fields
@app.post("/api/categories")
def create_category(body: sc.CategoryCreate):
    with db.session(write=True) as conn:
        if one(conn, "SELECT id FROM categories WHERE name=?", (body.name,)):
            raise HTTPException(409, "Category already exists")
        last = conn.execute("SELECT COALESCE(MAX(sort), -1) FROM categories").fetchone()[0]
        cur = conn.execute("INSERT INTO categories (name, sort, track_units) VALUES (?,?,?)", (body.name, last + 1, 1 if body.track_units else 0))
        if body.copy_from:                    # start from another category's fields
            need(conn, "SELECT id FROM categories WHERE id=?", (body.copy_from,), "Category to copy")
            conn.execute("INSERT INTO category_fields (category_id, field_id, in_title, sort) "
                         "SELECT ?, field_id, in_title, sort FROM category_fields WHERE category_id=?",
                         (cur.lastrowid, body.copy_from))
        return one(conn, "SELECT * FROM categories WHERE id=?", (cur.lastrowid,))


@app.patch("/api/categories/{cat_id}")
def update_category(cat_id: int, body: sc.CategoryUpdate):
    with db.session(write=True) as conn:
        need(conn, "SELECT id FROM categories WHERE id=?", (cat_id,), "Category")
        if body.name is not None:
            if one(conn, "SELECT id FROM categories WHERE name=? AND id<>?", (body.name, cat_id)):
                raise HTTPException(409, "Category already exists")
            conn.execute("UPDATE categories SET name=? WHERE id=?", (body.name, cat_id))
        if body.track_units is not None:
            lot = one(conn, "SELECT title, quantity FROM items WHERE category_id=? AND quantity > 1", (cat_id,))
            if body.track_units and lot:
                raise HTTPException(409, f"\"{lot['title']}\" is one entry with a quantity of {lot['quantity']}. Set the quantity of every item in "
                                         "this category to 1 first, and add the others as their own entries.")
            conn.execute("UPDATE categories SET track_units=? WHERE id=?", (1 if body.track_units else 0, cat_id))
        return {"ok": True}


@app.delete("/api/categories/{cat_id}")
def delete_category(cat_id: int):
    with db.session(write=True) as conn:
        if one(conn, "SELECT id FROM items WHERE category_id=?", (cat_id,)):
            raise HTTPException(409, "Items still use this category.")
        conn.execute("DELETE FROM categories WHERE id=?", (cat_id,))      # its field links go too; the fields stay in the library
        return {"ok": True}


# ------------------------------------------------------------------ the shared field library
def link_field(conn, cat_id, field_id, in_title=False):
    """Show a field in a category (at the end). Does nothing if it is already there."""
    if one(conn, "SELECT 1 FROM category_fields WHERE category_id=? AND field_id=?", (cat_id, field_id)):
        return
    last = conn.execute("SELECT COALESCE(MAX(sort), -1) FROM category_fields WHERE category_id=?", (cat_id,)).fetchone()[0]
    conn.execute("INSERT INTO category_fields (category_id, field_id, in_title, sort) VALUES (?,?,?,?)",
                 (cat_id, field_id, 1 if in_title else 0, last + 1))


def items_with_value(conn, category_ids, key):
    """Items in these categories that currently have a value saved under this field key."""
    return [i for i in rows(conn, "SELECT id, category_id, specs FROM items")
            if i["category_id"] in category_ids and json.loads(i["specs"] or "{}").get(key) is not None]


def clear_values(conn, category_ids, key):
    for item in items_with_value(conn, category_ids, key):
        specs = json.loads(item["specs"])
        del specs[key]
        conn.execute("UPDATE items SET specs=? WHERE id=?", (json.dumps(specs), item["id"]))


def field_categories(conn, field_id):
    return [r["category_id"] for r in rows(conn, "SELECT category_id FROM category_fields WHERE field_id=?", (field_id,))]


@app.post("/api/fields")
def create_field(body: sc.FieldCreate):
    """Adds a field to the library and shows it in the chosen categories (or all of them)."""
    with db.session(write=True) as conn:
        if one(conn, "SELECT id FROM fields WHERE label=? COLLATE NOCASE", (body.label,)):
            raise HTTPException(409, "A field with that name already exists. Reuse it instead of creating it again.")
        list_id = body.list_id if body.type == "dropdown" else None
        if body.type == "dropdown":
            if not list_id:           # use the list named like the field, or make a new one
                existing = one(conn, "SELECT id FROM lists WHERE name=?", (body.label,))
                list_id = existing["id"] if existing else conn.execute(
                    "INSERT INTO lists (name, manual) VALUES (?,0)", (body.label,)).lastrowid
            need(conn, "SELECT id FROM lists WHERE id=?", (list_id,), "List")
        key, n = db.slug(body.label), 2
        while one(conn, "SELECT id FROM fields WHERE key=?", (key,)):
            key, n = f"{db.slug(body.label)}_{n}", n + 1
        fid = conn.execute("INSERT INTO fields (key, label, type, list_id) VALUES (?,?,?,?)",
                           (key, body.label, body.type, list_id)).lastrowid
        cats = [c["id"] for c in rows(conn, "SELECT id FROM categories")] if body.all_categories else body.category_ids
        for cid in cats:
            need(conn, "SELECT id FROM categories WHERE id=?", (cid,), "Category")
            link_field(conn, cid, fid, body.in_title)
        return next(f for f in get_fields(conn) if f["id"] == fid)


@app.patch("/api/fields/{field_id}")
def update_field(field_id: int, body: sc.FieldUpdate):
    with db.session(write=True) as conn:
        f = need(conn, "SELECT * FROM fields WHERE id=?", (field_id,), "Field")
        label, list_id = f["label"], f["list_id"]
        if body.label is not None and body.label != label:
            if one(conn, "SELECT id FROM fields WHERE label=? COLLATE NOCASE AND id<>?", (body.label, field_id)):
                raise HTTPException(409, "A field with that name already exists")
            label = body.label
        if f["type"] == "dropdown" and body.list_id is not None and body.list_id != f["list_id"]:
            need(conn, "SELECT id FROM lists WHERE id=?", (body.list_id,), "List")
            used = items_with_value(conn, field_categories(conn, field_id), f["key"])
            if used:   # old option ids belong to the old list; switching would lose them
                raise HTTPException(409, f"{len(used)} item(s) already have a value for this field. "
                                         "Clear those first, or keep the same list and rename/merge options instead.")
            list_id = body.list_id
        conn.execute("UPDATE fields SET label=?, list_id=? WHERE id=?", (label, list_id, field_id))
        return {"ok": True}


@app.get("/api/fields/{field_id}/usage")
def field_usage(field_id: int):
    with db.session() as conn:
        f = need(conn, "SELECT * FROM fields WHERE id=?", (field_id,), "Field")
        return {"items": len(items_with_value(conn, field_categories(conn, field_id), f["key"]))}


@app.delete("/api/fields/{field_id}")
def delete_field(field_id: int):
    """Removes the field from the library, from every category, and the values saved for it on items."""
    with db.session(write=True) as conn:
        f = need(conn, "SELECT * FROM fields WHERE id=?", (field_id,), "Field")
        clear_values(conn, field_categories(conn, field_id), f["key"])
        conn.execute("DELETE FROM fields WHERE id=?", (field_id,))
        return {"ok": True}


@app.post("/api/fields/{field_id}/apply-all")
def apply_field_to_all(field_id: int):
    with db.session(write=True) as conn:
        need(conn, "SELECT id FROM fields WHERE id=?", (field_id,), "Field")
        for c in rows(conn, "SELECT id FROM categories"):
            link_field(conn, c["id"], field_id)
        return {"ok": True}


@app.post("/api/categories/{cat_id}/fields/reorder")
def reorder_fields(cat_id: int, body: sc.ReorderIn):
    with db.session(write=True) as conn:
        for n, fid in enumerate(body.ids):
            conn.execute("UPDATE category_fields SET sort=? WHERE field_id=? AND category_id=?", (n, fid, cat_id))
        return {"ok": True}


@app.put("/api/categories/{cat_id}/fields/{field_id}")
def use_field(cat_id: int, field_id: int, body: sc.FieldLink):
    """Show a library field in this category, or change whether it feeds the auto title."""
    with db.session(write=True) as conn:
        need(conn, "SELECT id FROM categories WHERE id=?", (cat_id,), "Category")
        need(conn, "SELECT id FROM fields WHERE id=?", (field_id,), "Field")
        link_field(conn, cat_id, field_id, body.in_title)
        if body.in_title is not None:
            conn.execute("UPDATE category_fields SET in_title=? WHERE category_id=? AND field_id=?",
                         (1 if body.in_title else 0, cat_id, field_id))
        return {"ok": True}


@app.delete("/api/categories/{cat_id}/fields/{field_id}")
def stop_using_field(cat_id: int, field_id: int):
    """Hide a field in this category (it stays in the library). Values items of this category saved for it are cleared."""
    with db.session(write=True) as conn:
        f = need(conn, "SELECT * FROM fields WHERE id=?", (field_id,), "Field")
        need(conn, "SELECT 1 FROM category_fields WHERE category_id=? AND field_id=?", (cat_id, field_id), "Field in category")
        clear_values(conn, [cat_id], f["key"])
        conn.execute("DELETE FROM category_fields WHERE category_id=? AND field_id=?", (cat_id, field_id))
        return {"ok": True}


@app.patch("/api/settings")
def update_settings(body: sc.SettingsUpdate):
    with db.session(write=True) as conn:
        for key in body.model_fields_set:
            value = getattr(body, key)
            if value is None and key != "default_platform_id":
                raise HTTPException(422, f"{key} cannot be empty")
            if key == "default_platform_id" and value is not None:
                check_platform_open(conn, value)
            conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                         (key, json.dumps(value)))
        return get_settings(conn)


@app.post("/api/platforms")
def create_platform(body: sc.PlatformCreate):
    with db.session(write=True) as conn:
        if one(conn, "SELECT id FROM platforms WHERE name=?", (body.name,)):
            raise HTTPException(409, "Platform already exists")
        cur = conn.execute("INSERT INTO platforms (name, fee_pct, fee_fixed_cents) VALUES (?,?,?)",
                           (body.name, body.fee_pct, to_cents(body.fee_fixed) or 0))
        return platform_out(one(conn, "SELECT * FROM platforms WHERE id=?", (cur.lastrowid,)))


@app.patch("/api/platforms/{pid}")
def update_platform(pid: int, body: sc.PlatformUpdate):
    with db.session(write=True) as conn:
        p = need(conn, "SELECT * FROM platforms WHERE id=?", (pid,), "Platform")
        name = body.name if body.name is not None else p["name"]
        if one(conn, "SELECT id FROM platforms WHERE name=? AND id<>?", (name, pid)):
            raise HTTPException(409, "Platform already exists")
        pct = body.fee_pct if body.fee_pct is not None else p["fee_pct"]
        fixed = to_cents(body.fee_fixed) if "fee_fixed" in body.model_fields_set else p["fee_fixed_cents"]
        archived = (1 if body.archived else 0) if body.archived is not None else p["archived"]
        conn.execute("UPDATE platforms SET name=?, fee_pct=?, fee_fixed_cents=?, archived=? WHERE id=?", (name, pct, fixed or 0, archived, pid))
        return {"ok": True}


@app.delete("/api/platforms/{pid}")
def delete_platform(pid: int):
    with db.session(write=True) as conn:
        used = one(conn, "SELECT id FROM listings WHERE platform_id=? UNION SELECT id FROM sales WHERE platform_id=?", (pid, pid))
        if used:
            raise HTTPException(409, "Listings or sales use this platform.")
        conn.execute("DELETE FROM platforms WHERE id=?", (pid,))
        return {"ok": True}


# ------------------------------------------------------------------ items
MONEY_COLS = (("cost", "cost_cents"), ("other_cost", "other_cost_cents"), ("asking_price", "asking_cents"), ("min_offer", "min_offer_cents"))


def sanitize_specs(conn, category_id, specs, sent=()):
    """Keep only fields the category defines, coerced to the right type. A dropdown choice that no longer exists is refused when it is one
    of the `sent` keys (an old page still offers it); in what was stored before it is dropped."""
    out = {}
    for f in rows(conn, CAT_FIELDS_SQL + " WHERE cf.category_id=?", (category_id,)):
        value = (specs or {}).get(f["key"])
        if value is None or value == "":
            continue
        if f["type"] == "dropdown":
            opt = one(conn, "SELECT id FROM list_options WHERE id=? AND list_id=?", (value, f["list_id"])) if isinstance(value, (int, str)) else None
            if opt:
                out[f["key"]] = opt["id"]
            elif f["key"] in sent:
                raise HTTPException(400, f"{f['label']}: this choice no longer exists. Load the page again and choose another one.")
        elif f["type"] == "number":
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError):
                number = math.nan
            if not math.isfinite(number):                      # "nan" and "inf" can't be sent back as JSON: the inventory would not load
                raise HTTPException(400, f"{f['label']} must be a number")
            out[f["key"]] = number
        elif f["type"] == "yesno":
            out[f["key"]] = bool(value)
        else:
            out[f["key"]] = str(value).strip()[:300]
    return out


def touch_options(conn, specs, condition_id):
    """Remember which options were just used so the UI can list 'recent' first."""
    ids = [v for v in specs.values() if isinstance(v, int) and not isinstance(v, bool)]
    if condition_id:
        ids.append(condition_id)
    for oid in ids:
        conn.execute("UPDATE list_options SET last_used=? WHERE id=?", (now(), oid))


def sold_units(conn, item_id, exclude_sale_id=None):
    return conn.execute("SELECT COALESCE(SUM(quantity), 0) FROM sales WHERE item_id=? AND id<>?",
                        (item_id, exclude_sale_id or 0)).fetchone()[0]


def build_item(conn, data, existing=None):
    """Turn request data (+ the existing row, when updating) into validated database columns."""
    ex = existing or {}
    get = lambda key: data[key] if key in data else ex.get(key)
    category_id = get("category_id")
    cat = need(conn, "SELECT name, track_units FROM categories WHERE id=?", (category_id,), "Category")
    quantity = get("quantity") or 1
    if cat["track_units"] and quantity != 1:
        raise HTTPException(400, f"{cat['name']}: every piece is its own entry, so the quantity has to be 1. Add the others with \"Add more like this\".")
    condition_id = get("condition_id") or None
    if condition_id:   # a condition must come from the Condition list
        row = one(conn, "SELECT l.name FROM list_options o JOIN lists l ON l.id=o.list_id WHERE o.id=?", (condition_id,))
        if not row or not is_condition_list(row["name"]):
            raise HTTPException(400, "Condition must be chosen from the Condition list")
    sent = data.get("specs") or {}                             # only the specs that changed (null = clear); the others stay
    specs_in = {**json.loads(ex.get("specs") or "{}"), **sent}
    when = data.get("date_acquired") or ex.get("date_acquired") or date.today()
    out = {
        "title": get("title"), "category_id": category_id, "condition_id": condition_id,
        "quantity": quantity, "serial": get("serial"), "location": get("location"), "notes": get("notes"), "listing_notes": get("listing_notes"),
        "date_acquired": when.isoformat() if hasattr(when, "isoformat") else when,
        "specs": sanitize_specs(conn, category_id, specs_in, sent),
    }
    for api_name, col in MONEY_COLS:
        out[col] = to_cents(data[api_name]) if api_name in data else ex.get(col)
    return out


def running_listing(conn, item_id):
    return one(conn, "SELECT id FROM listings WHERE item_id=? AND active=1", (item_id,))


def sync_listed(conn, item_id):
    """After a listing is ended, started again or deleted: "listed" means that at least one is running."""
    status = one(conn, "SELECT status FROM items WHERE id=?", (item_id,))["status"]
    running = running_listing(conn, item_id)
    if status == "listed" and not running:
        status = "ready"
    elif status in ("acquired", "ready") and running:
        status = "listed"
    else:
        return
    conn.execute("UPDATE items SET status=?, updated_at=? WHERE id=?", (status, now(), item_id))


def sync_status(conn, item_id):
    """Keep the item's status in step with its sales: sold out -> sold/shipped, units back -> in stock."""
    item = one(conn, "SELECT status, quantity FROM items WHERE id=?", (item_id,))
    sales = rows(conn, "SELECT quantity, shipped FROM sales WHERE item_id=?", (item_id,))
    units = sum(s["quantity"] for s in sales)
    if sales and units >= item["quantity"]:
        status = "shipped" if all(s["shipped"] for s in sales) else "sold"
    elif item["status"] in ("sold", "shipped"):
        status = "listed" if running_listing(conn, item_id) else "ready"
    else:
        return
    conn.execute("UPDATE items SET status=?, updated_at=? WHERE id=?", (status, now(), item_id))


def next_asset_tag(conn):
    return db.next_asset_tag(conn)


def insert_item(conn, body: sc.ItemCreate):
    """Validate and insert one new item; returns its id. Shared by the item form and the CSV import."""
    if body.status not in db.MANUAL_STATUSES:
        raise HTTPException(400, "New items can only be Acquired, Ready, Listed or Removed. Sold is set by recording a sale.")
    v = build_item(conn, body.model_dump())
    if body.asset_tag:                                     # a tag that came with the data (CSV import): keep it if it is free
        if one(conn, "SELECT id FROM items WHERE asset_tag = ? COLLATE NOCASE", (body.asset_tag,)):
            raise HTTPException(409, f"Asset tag {body.asset_tag} is already used by another item")
        v["asset_tag"] = body.asset_tag
    else:
        v["asset_tag"] = next_asset_tag(conn)
    v["status"] = body.status
    touch_options(conn, v["specs"], v["condition_id"])
    v["specs"] = json.dumps(v["specs"])
    return conn.execute(f"INSERT INTO items ({', '.join(v)}) VALUES ({', '.join('?' * len(v))})", list(v.values())).lastrowid


@app.post("/api/items")
def create_item(body: sc.ItemCreate):
    with db.session(write=True) as conn:
        return load_items(conn, insert_item(conn, body))[0]


def change_item(conn, item_id, data):
    """Change an item; data holds only the fields to change. Shared by the item form and "change several"."""
    existing = need(conn, "SELECT * FROM items WHERE id=?", (item_id,), "Item")
    data = {k: v for k, v in data.items() if v is not None or k not in ("title", "category_id", "quantity", "status")}   # these can't be cleared
    sold = sold_units(conn, item_id)
    quantity = data.get("quantity", existing["quantity"])
    if quantity < sold:
        raise HTTPException(400, f"{sold} unit(s) are already sold, so the quantity can't be below that.")
    status = existing["status"]
    new_status = data.pop("status", None)
    if new_status and new_status != existing["status"]:
        if new_status not in db.MANUAL_STATUSES:
            raise HTTPException(400, "Sold/Shipped are set by recording a sale, not by hand.")
        if sold > 0 and sold >= quantity:
            raise HTTPException(400, "This item is fully sold. Delete its sale(s) before changing the status.")
        status = new_status
    v = build_item(conn, data, existing)
    v["status"] = status
    touch_options(conn, v["specs"], v["condition_id"])
    v["specs"] = json.dumps(v["specs"])
    sets = ", ".join(f"{k}=?" for k in v)
    conn.execute(f"UPDATE items SET {sets}, updated_at=? WHERE id=?", list(v.values()) + [now(), item_id])
    sync_status(conn, item_id)


@app.patch("/api/items/{item_id}")
def update_item(item_id: int, body: sc.ItemUpdate):
    with db.session(write=True) as conn:
        change_item(conn, item_id, body.model_dump(exclude_unset=True))
        return load_items(conn, item_id)[0]


@app.post("/api/items/bulk")
def change_many(body: sc.ItemBulk):
    """The same change to several items at once: all of them, or none. The status of sold items follows their sale, so it is left alone."""
    changes = body.model_dump(exclude_unset=True, exclude={"ids"})
    if not changes:
        raise HTTPException(400, "Nothing to change was filled in.")
    kept_status = 0
    with db.session(write=True) as conn:
        for item_id in dict.fromkeys(body.ids):
            item = need(conn, "SELECT status FROM items WHERE id=?", (item_id,), "Item")
            data = dict(changes)
            if "status" in data and item["status"] in ("sold", "shipped"):
                del data["status"]
                kept_status += 1
            change_item(conn, item_id, data)
    return {"changed": len(set(body.ids)), "kept_status": kept_status}


@app.post("/api/items/{item_id}/copies")
def add_copies(item_id: int, body: sc.CopiesIn):
    """More laptops of the same kind: one new item per serial number, with everything else copied from this one."""
    with db.session(write=True) as conn:
        src = need(conn, "SELECT i.*, c.track_units FROM items i JOIN categories c ON c.id=i.category_id WHERE i.id=?", (item_id,), "Item")
        if not src["track_units"]:
            raise HTTPException(400, "This item has a quantity. Raise that instead of adding copies.")
        serials = [(x or "").strip() for x in body.serials]
        given = [x for x in serials if x]
        lower = [x.lower() for x in given]
        twice = next((x for x in given if lower.count(x.lower()) > 1), None)
        if twice:                                          # the scanner read the same laptop twice
            raise HTTPException(400, f"Serial number {twice} is in the list twice.")
        for x in given:
            there = one(conn, "SELECT asset_tag FROM items WHERE serial=? COLLATE NOCASE AND status IN ('acquired', 'ready', 'listed')", (x,))
            if there:
                raise HTTPException(409, f"Serial number {x} is already in stock as {there['asset_tag']}.")
        row = {k: src[k] for k in ("title", "category_id", "condition_id", "cost_cents", "asking_cents", "min_offer_cents", "location",
                                   "notes", "listing_notes", "date_acquired", "specs")}
        row["status"] = src["status"] if src["status"] in OPEN_STATUSES else get_settings(conn)["default_status"]
        if "cost" in body.model_fields_set:
            row["cost_cents"] = to_cents(body.cost)
        row["other_cost_cents"] = to_cents(body.other_cost)
        if body.date_acquired:
            row["date_acquired"] = body.date_acquired.isoformat()
        photos = rows(conn, "SELECT filename, thumb, sort, is_cover FROM photos WHERE item_id=? ORDER BY sort, id", (item_id,)) if body.photos else []
        ids = []
        for serial in serials:
            new = dict(row, serial=serial or None, asset_tag=next_asset_tag(conn))
            new_id = conn.execute(f"INSERT INTO items ({', '.join(new)}) VALUES ({', '.join('?' * len(new))})", list(new.values())).lastrowid
            for p in photos:                               # same files, own rows (see remove_photo_files)
                conn.execute("INSERT INTO photos (item_id, filename, thumb, sort, is_cover) VALUES (?,?,?,?,?)",
                             (new_id, p["filename"], p["thumb"], p["sort"], p["is_cover"]))
            ids.append(new_id)
        return {"ids": ids}


@app.delete("/api/items/{item_id}")
def delete_item(item_id: int):
    with db.session(write=True) as conn:
        photos = rows(conn, "SELECT filename, thumb FROM photos WHERE item_id=?", (item_id,))
        conn.execute("DELETE FROM items WHERE id=?", (item_id,))
    for p in photos:
        remove_photo_files(p)
    return {"ok": True}


def sale_math(s, cost_cents):
    """All cents. Profit = what you receive after fees and shipping, minus what the sold units cost you."""
    gross = s["sold_price_cents"] + s["shipping_charged_cents"]
    net = gross - s["fee_amount_cents"] - s["shipping_cost_cents"]
    basis = (cost_cents or 0) * s["quantity"]
    return {"gross": gross, "fees": s["fee_amount_cents"], "net": net, "basis": basis, "profit": net - basis}


def sale_out(s, cost_cents):
    m = sale_math(s, cost_cents)
    public = {
        "id": s["id"], "item_id": s["item_id"], "platform_id": s["platform_id"], "platform": s["platform"],
        "quantity": s["quantity"], "sold_price": to_dollars(s["sold_price_cents"]),
        "shipping_charged": to_dollars(s["shipping_charged_cents"]), "shipping_cost": to_dollars(s["shipping_cost_cents"]),
        "fee_pct": s["fee_pct"], "fee_fixed": to_dollars(s["fee_fixed_cents"]), "fee_amount": to_dollars(s["fee_amount_cents"]),
        "sold_at": s["sold_at"], "shipped": bool(s["shipped"]),
        "gross": to_dollars(m["gross"]), "net_proceeds": to_dollars(m["net"]),
        "cost_basis": to_dollars(m["basis"]), "profit": to_dollars(m["profit"]),
    }
    return public, m


def spec_view(specs, cat_fields, labels):
    """Readable spec list [{label, value}] and the in-title values for a {field key: value} dict."""
    shown, title_bits = [], []
    for f in cat_fields:
        value = specs.get(f["key"])
        if value is None:
            continue
        if f["type"] == "dropdown":
            value = labels.get(value)
        elif f["type"] == "yesno":
            value = "Yes" if value else "No"
        elif f["type"] == "number" and float(value).is_integer():
            value = int(value)
        if value in (None, ""):
            continue
        shown.append({"label": f["label"], "key": f["key"], "value": str(value)})
        if f["in_title"]:
            title_bits.append(str(value))
    return shown, title_bits


def load_items(conn, item_id=None, internal=False):
    """Items with category, photos, listings, sales and readable spec text.
    internal=True keeps the exact cents under "_c" for the dashboard."""
    where, args = ("WHERE i.id=?", (item_id,)) if item_id else ("", ())
    items = rows(conn, f"SELECT i.*, c.name AS category, c.track_units FROM items i JOIN categories c ON c.id=i.category_id {where} "
                       "ORDER BY i.id DESC", args)
    labels = {o["id"]: o["value"] for o in rows(conn, "SELECT id, value FROM list_options")}
    fields = {}
    for f in rows(conn, CAT_FIELDS_SQL + " ORDER BY cf.sort, f.id"):
        fields.setdefault(f["category_id"], []).append(f)
    photos, listings, sales = {}, {}, {}
    for p in rows(conn, "SELECT * FROM photos ORDER BY sort, id"):
        photos.setdefault(p["item_id"], []).append(p)
    for l in rows(conn, "SELECT l.*, p.name AS platform FROM listings l JOIN platforms p ON p.id=l.platform_id ORDER BY l.id"):
        l["price"] = to_dollars(l.pop("price_cents"))
        listings.setdefault(l["item_id"], []).append(l)
    for s in rows(conn, "SELECT s.*, p.name AS platform FROM sales s LEFT JOIN platforms p ON p.id=s.platform_id ORDER BY s.sold_at, s.id"):
        sales.setdefault(s["item_id"], []).append(s)
    today = date.today()
    for it in items:
        cost_c, other_c, ask_c = it.pop("cost_cents"), it.pop("other_cost_cents"), it.pop("asking_cents")
        total_c = None if cost_c is None and other_c is None else (cost_c or 0) + (other_c or 0)       # what one piece cost you in all
        it["other_cost"], it["total_cost"] = to_dollars(other_c), to_dollars(total_c)
        it["cost"], it["asking_price"], it["min_offer"] = to_dollars(cost_c), to_dollars(ask_c), to_dollars(it.pop("min_offer_cents"))
        specs = json.loads(it["specs"] or "{}")
        it["specs"] = specs
        it["condition"] = labels.get(it["condition_id"])
        shown, title_bits = spec_view(specs, fields.get(it["category_id"], []), labels)
        it["spec_text"] = shown
        it["summary"] = " · ".join(title_bits)
        it["serial"] = it["serial"] or ""
        # laptops of the same model are shown together in Inventory. Field keys never change, so renaming "Model" does no harm
        text = lambda v: labels.get(v, "") if isinstance(v, int) else str(v or "")       # dropdowns store option ids
        model = f"{text(specs.get('brand'))} {text(specs.get('model'))}".strip() if text(specs.get("model")) else ""
        it["model"] = model if it.pop("track_units") else ""
        it["photos"] = photos.get(it["id"], [])
        it["cover"] = next((p for p in it["photos"] if p["is_cover"]), it["photos"][0] if it["photos"] else None)
        it["listings"] = listings.get(it["id"], [])
        for l in it["listings"]:                               # the column is what you chose; once everything is sold nothing is for sale any more
            l["active"] = 1 if l["active"] and it["status"] not in ("sold", "shipped") else 0

        pub_sales, cents_sales = [], []
        for s in sales.get(it["id"], []):
            pub, m = sale_out(s, total_c)
            pub_sales.append(pub)
            cents_sales.append(dict(m, sale_id=s["id"], quantity=s["quantity"], sold_at=s["sold_at"], platform=s["platform"]))
        it["sales"] = pub_sales
        it["units_sold"] = sum(s["quantity"] for s in pub_sales)
        it["remaining"] = it["quantity"] - it["units_sold"]
        it["sold_total"] = to_dollars(sum(m["gross"] for m in cents_sales)) if cents_sales else None
        it["profit_total"] = to_dollars(sum(m["profit"] for m in cents_sales)) if cents_sales else None
        it["missing_cost"] = bool(pub_sales) and cost_c is None      # profit would be overstated

        # days in stock: freezes at the last sale once everything is sold
        try:
            start = date.fromisoformat((it["date_acquired"] or it["created_at"])[:10])
            end = today
            if cents_sales and it["remaining"] <= 0:
                end = min(today, date.fromisoformat(max(m["sold_at"] for m in cents_sales)))
            it["days_in_stock"] = max((end - start).days, 0)
        except ValueError:
            it["days_in_stock"] = None
        if internal:
            it["_c"] = {"cost": total_c, "asking": ask_c, "sales": cents_sales}
    return items


@app.get("/api/items")
def list_items():
    with db.session() as conn:
        return load_items(conn)


@app.get("/api/items/{item_id}")
def get_item(item_id: int):
    """One item, plus the others of the same model ("same_model") for the list on its page."""
    with db.session() as conn:
        items = load_items(conn)
    found = next((i for i in items if i["id"] == item_id), None)
    if not found:
        raise HTTPException(404, "Item not found")
    keys = ("id", "asset_tag", "serial", "status", "condition", "asking_price", "spec_text")
    same = [i for i in items if found["model"] and i["id"] != item_id and i["category_id"] == found["category_id"]
            and i["model"].lower() == found["model"].lower()]
    return dict(found, same_model=[{k: i[k] for k in keys} for i in same])


@app.get("/api/tag/{tag:path}")          # :path because a tag that came with a CSV import may hold a "/"
def find_by_tag(tag: str):
    """Which item has this asset tag? (QR codes link to #/tag/FL-000042, which the app resolves with this.)"""
    with db.session() as conn:
        found = one(conn, "SELECT id FROM items WHERE asset_tag = ? COLLATE NOCASE", (tag,))
    if not found:
        raise HTTPException(404, f"No item has asset tag {tag}")
    return found


@app.get("/api/qr.svg")
def qr_svg(text: str):
    """A QR code for `text` as SVG (sharp at any print size). Used by the label printer."""
    if not text or len(text) > 500:
        raise HTTPException(400, "Text for the QR code must be 1 to 500 characters")
    buf = io.BytesIO()
    segno.make(text, error="m", micro=False).save(buf, kind="svg", scale=1, border=3, xmldecl=False, svgns=True, nl=False, omitsize=True, light="#fff", dark="#000")
    return Response(buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/items/{item_id}/listing-text")
def listing_text(item_id: int):
    """A ready-to-paste title + description built from the item's structured fields."""
    with db.session() as conn:
        found = load_items(conn, item_id)
    if not found:
        raise HTTPException(404, "Item not found")
    it = found[0]
    lines = []
    if it["condition"]:
        lines.append(f"Condition: {it['condition']}")
    lines += [f"{s['label']}: {s['value']}" for s in it["spec_text"]]
    if it["listing_notes"]:                # it["notes"] are internal: they stay out
        lines += ["", it["listing_notes"]]
    return {"title": it["title"], "body": "\n".join(lines)}


# ------------------------------------------------------------------ photos
MAX_FULL, MAX_THUMB = 1600, 400


def photo_path(name):
    """Where a photo file is. Only the last part of the name counts: a restored database may hold anything, and no name may
    reach outside the photos folder."""
    return os.path.join(db.PHOTO_DIR, os.path.basename(name))


def remove_photo_files(p):
    """Delete a photo's files, unless another item still shows them (copies made with "Add more like this" share the files)."""
    with db.session() as conn:
        if one(conn, "SELECT id FROM photos WHERE filename=?", (p["filename"],)):
            return
    for name in (p["filename"], p["thumb"]):
        try:
            os.remove(photo_path(name))
        except (FileNotFoundError, IsADirectoryError):      # ".." is a folder, not a photo
            pass


def process_image(data):
    """Decode, fix rotation, strip metadata (incl. GPS) and make a full-size + thumbnail JPEG, all in memory."""
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
    if img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info:     # JPEG has no transparency: put it on white, or it turns black
        img = img.convert("RGBA")
        img = Image.alpha_composite(Image.new("RGBA", img.size, "white"), img)
    img = img.convert("RGB")
    img.info.pop("comment", None)          # the JPEG step would copy a comment block from the original into the new file
    result = []
    for size, quality in ((MAX_FULL, 85), (MAX_THUMB, 80)):
        copy = img.copy()
        copy.thumbnail((size, size))
        buf = io.BytesIO()
        copy.save(buf, "JPEG", quality=quality, optimize=True)
        result.append(buf.getvalue())
    return result


@app.post("/api/items/{item_id}/photos")
def upload_photos(item_id: int, files: list[UploadFile] = File(...)):
    """Plain `def` so FastAPI runs it in a worker thread - big uploads don't block other requests."""
    with db.session() as conn:
        need(conn, "SELECT id FROM items WHERE id=?", (item_id,), "Item")
    # 1) decode everything first: a bad file means nothing at all is saved
    processed = []
    for upload in files:
        data = upload.file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, f"{upload.filename} is larger than {MAX_UPLOAD_BYTES // 1024 // 1024} MB")
        try:
            processed.append(process_image(data))
        except Exception:
            raise HTTPException(400, f"{upload.filename} is not a readable image")
    # 2) write files + rows; if anything fails, remove the files again
    written, saved = [], []
    try:
        with db.session(write=True) as conn:
            need(conn, "SELECT id FROM items WHERE id=?", (item_id,), "Item")            # not deleted in the meantime
            has_cover = bool(one(conn, "SELECT id FROM photos WHERE item_id=? AND is_cover=1", (item_id,)))
            last = conn.execute("SELECT COALESCE(MAX(sort), -1) FROM photos WHERE item_id=?", (item_id,)).fetchone()[0]
            for full_bytes, thumb_bytes in processed:
                name = uuid.uuid4().hex
                full, thumb = f"{name}.jpg", f"{name}_t.jpg"
                for fname, blob in ((full, full_bytes), (thumb, thumb_bytes)):
                    written.append(fname)
                    with open(os.path.join(db.PHOTO_DIR, fname), "wb") as fh:
                        fh.write(blob)
                last += 1
                cur = conn.execute("INSERT INTO photos (item_id, filename, thumb, sort, is_cover) VALUES (?,?,?,?,?)",
                                   (item_id, full, thumb, last, 0 if has_cover else 1))
                has_cover = True
                saved.append(one(conn, "SELECT * FROM photos WHERE id=?", (cur.lastrowid,)))
    except Exception:
        for fname in written:
            remove_photo_files({"filename": fname, "thumb": fname})
        raise
    return saved


def safe_name(text):
    """A title as a folder name that Windows, Mac and Linux all accept: at most 60 characters, cut after a whole word."""
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f\s]+', " ", text).strip(" .")
    if len(text) > 60:
        text = text[:61].rpartition(" ")[0] or text[:60]
    return text.strip(" .")


def file_tag(tag):
    """An asset tag as part of a file name. A tag that came with a CSV import may hold a "/" or ":", or start with a dot
    (a tag ".." would become a "../" folder in the zip)."""
    return re.sub(r'^\.|[<>:"/\\|?*\x00-\x1f]', "_", tag)


@app.get("/api/photos.zip")
def photos_zip(ids: str):
    """Download the photos of these items (ids=5,12) in one zip. Several items: one folder per item, e.g. "FL-000005 HP ProBook 455 G8/".
    Names are FL-000005-1.jpg, -2.jpg...: the cover first, then the order on the item's page."""
    wanted = list(dict.fromkeys(int(x) for x in ids.split(",") if x.isascii() and x.isdigit() and len(x) < 10))
    found = []
    with db.session() as conn:
        for item_id in wanted:
            item = one(conn, "SELECT asset_tag, title FROM items WHERE id=?", (item_id,))
            photos = rows(conn, "SELECT filename FROM photos WHERE item_id=? ORDER BY is_cover DESC, sort, id", (item_id,))
            files = [f for f in (photo_path(p["filename"]) for p in photos) if os.path.isfile(f)]
            if files:
                found.append((item, files))
    if not found:
        raise HTTPException(404, "These items have no photos.")
    tmp = tempfile.mkdtemp(prefix="flipr-photos-")
    try:
        zip_path = os.path.join(tmp, "photos.zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as z:       # photos are already compressed
            for item, files in found:
                tag = file_tag(item["asset_tag"])
                folder = f"{tag} {safe_name(item['title'])}".strip() + "/" if len(found) > 1 else ""
                for n, full in enumerate(files, 1):
                    z.write(full, f"{folder}{tag}-{n}{os.path.splitext(full)[1]}")
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    name = f"{file_tag(found[0][0]['asset_tag'])}-photos.zip" if len(found) == 1 else f"flipr-photos-{datetime.now():%Y-%m-%d}.zip"
    return FileResponse(zip_path, media_type="application/zip", filename=name,
                        background=BackgroundTask(shutil.rmtree, tmp, True))     # delete the temp folder after sending


@app.delete("/api/photos/{photo_id}")
def delete_photo(photo_id: int):
    with db.session(write=True) as conn:
        p = need(conn, "SELECT * FROM photos WHERE id=?", (photo_id,), "Photo")
        conn.execute("DELETE FROM photos WHERE id=?", (photo_id,))
        if p["is_cover"]:  # promote the next photo to cover
            nxt = one(conn, "SELECT id FROM photos WHERE item_id=? ORDER BY sort, id LIMIT 1", (p["item_id"],))
            if nxt:
                conn.execute("UPDATE photos SET is_cover=1 WHERE id=?", (nxt["id"],))
    remove_photo_files(p)
    return {"ok": True}


@app.post("/api/photos/{photo_id}/cover")
def set_cover(photo_id: int):
    with db.session(write=True) as conn:
        p = need(conn, "SELECT * FROM photos WHERE id=?", (photo_id,), "Photo")
        conn.execute("UPDATE photos SET is_cover=0 WHERE item_id=?", (p["item_id"],))
        conn.execute("UPDATE photos SET is_cover=1 WHERE id=?", (photo_id,))
        return {"ok": True}


@app.post("/api/items/{item_id}/photos/reorder")
def reorder_photos(item_id: int, body: sc.ReorderIn):
    with db.session(write=True) as conn:
        for n, pid in enumerate(body.ids):
            conn.execute("UPDATE photos SET sort=? WHERE id=? AND item_id=?", (n, pid, item_id))
        return {"ok": True}


# ------------------------------------------------------------------ listings
@app.post("/api/items/{item_id}/listings")
def add_listing(item_id: int, body: sc.ListingCreate):
    with db.session(write=True) as conn:
        item = need(conn, "SELECT * FROM items WHERE id=?", (item_id,), "Item")
        check_platform_open(conn, body.platform_id)
        conn.execute("INSERT INTO listings (item_id, platform_id, url, price_cents, listed_at, active) VALUES (?,?,?,?,?,1)",
                     (item_id, body.platform_id, body.url, to_cents(body.price), (body.listed_at or date.today()).isoformat()))
        if item["status"] in ("acquired", "ready"):   # listing it means it is now listed
            conn.execute("UPDATE items SET status='listed', updated_at=? WHERE id=?", (now(), item_id))
        return {"ok": True}


@app.patch("/api/listings/{listing_id}")
def update_listing(listing_id: int, body: sc.ListingUpdate):
    with db.session(write=True) as conn:
        l = need(conn, "SELECT * FROM listings WHERE id=?", (listing_id,), "Listing")
        sent = body.model_fields_set
        conn.execute("UPDATE listings SET url=?, price_cents=?, active=? WHERE id=?",
                     (body.url if "url" in sent else l["url"],
                      to_cents(body.price) if "price" in sent else l["price_cents"],
                      (1 if body.active else 0) if body.active is not None else l["active"], listing_id))
        if body.active is not None:
            sync_listed(conn, l["item_id"])
        return {"ok": True}


@app.delete("/api/listings/{listing_id}")
def delete_listing(listing_id: int):
    with db.session(write=True) as conn:
        l = one(conn, "SELECT item_id FROM listings WHERE id=?", (listing_id,))
        if l:
            conn.execute("DELETE FROM listings WHERE id=?", (listing_id,))
            sync_listed(conn, l["item_id"])
        return {"ok": True}


# ------------------------------------------------------------------ sales (an item can have many)
def sale_columns(conn, body: sc.SaleIn, old=None):
    """Validate a sale and compute its fee: (price + shipping charged) x pct + fixed, unless a total fee is given.
    old = the sale that is edited: it may keep an archived platform, and it keeps its date when none is sent."""
    if body.platform_id:
        check_platform_open(conn, body.platform_id, old["platform_id"] if old else None)
    sold = to_cents(body.sold_price)
    ship_charged = to_cents(body.shipping_charged) or 0
    fixed = to_cents(body.fee_fixed) or 0
    fee = to_cents(body.fee_amount) if body.fee_amount is not None else percent_of(sold + ship_charged, body.fee_pct) + fixed
    return {
        "platform_id": body.platform_id, "quantity": body.quantity, "sold_price_cents": sold,
        "shipping_charged_cents": ship_charged, "shipping_cost_cents": to_cents(body.shipping_cost) or 0,
        "fee_pct": body.fee_pct, "fee_fixed_cents": fixed, "fee_amount_cents": fee,
        "sold_at": body.sold_at.isoformat() if body.sold_at else old["sold_at"] if old else date.today().isoformat(), "shipped": 1 if body.shipped else 0,
    }


def check_units(conn, item, quantity, exclude_sale_id=None):
    left = item["quantity"] - sold_units(conn, item["id"], exclude_sale_id)
    if quantity > left:
        raise HTTPException(400, f"Only {left} unit(s) left to sell.")


@app.post("/api/items/{item_id}/sales")
def add_sale(item_id: int, body: sc.SaleIn):
    with db.session(write=True) as conn:
        item = need(conn, "SELECT * FROM items WHERE id=?", (item_id,), "Item")
        check_units(conn, item, body.quantity)
        v = sale_columns(conn, body)
        conn.execute(f"INSERT INTO sales (item_id, {', '.join(v)}) VALUES (?, {', '.join('?' * len(v))})", [item_id] + list(v.values()))
        sync_status(conn, item_id)
        return load_items(conn, item_id)[0]


@app.put("/api/sales/{sale_id}")
def update_sale(sale_id: int, body: sc.SaleIn):
    with db.session(write=True) as conn:
        sale = need(conn, "SELECT * FROM sales WHERE id=?", (sale_id,), "Sale")
        item = need(conn, "SELECT * FROM items WHERE id=?", (sale["item_id"],), "Item")
        check_units(conn, item, body.quantity, exclude_sale_id=sale_id)
        v = sale_columns(conn, body, old=sale)
        conn.execute(f"UPDATE sales SET {', '.join(k + '=?' for k in v)} WHERE id=?", list(v.values()) + [sale_id])
        sync_status(conn, item["id"])
        return load_items(conn, item["id"])[0]


@app.patch("/api/sales/{sale_id}")
def mark_shipped(sale_id: int, body: sc.SaleUpdate):
    with db.session(write=True) as conn:
        sale = need(conn, "SELECT item_id FROM sales WHERE id=?", (sale_id,), "Sale")
        conn.execute("UPDATE sales SET shipped=? WHERE id=?", (1 if body.shipped else 0, sale_id))
        sync_status(conn, sale["item_id"])
        return load_items(conn, sale["item_id"])[0]


@app.delete("/api/sales/{sale_id}")
def delete_sale(sale_id: int):
    with db.session(write=True) as conn:
        sale = need(conn, "SELECT * FROM sales WHERE id=?", (sale_id,), "Sale")
        conn.execute("DELETE FROM sales WHERE id=?", (sale_id,))
        sync_status(conn, sale["item_id"])
        return load_items(conn, sale["item_id"])[0]


# ------------------------------------------------------------------ dashboard + export
def listed_price(item):
    """What one piece of a listed item is offered for, in cents: the lowest price of its running listings (listed on two sites, it still
    sells once), or the asking price when no listing has a price."""
    prices = [to_cents(l["price"]) for l in item["listings"] if l["active"] and l["price"] is not None]
    return min(prices, default=item["_c"]["asking"]) or 0


@app.get("/api/dashboard")
def dashboard():
    with db.session() as conn:
        items = load_items(conn, internal=True)
        stale_days = get_settings(conn)["stale_days"]
    this_month = date.today().isoformat()[:7]                  # YYYY-MM
    stock = [i for i in items if i["status"] in OPEN_STATUSES and i["remaining"] > 0]
    listed = [i for i in stock if i["status"] == "listed"]
    all_sales = [(i, m) for i in items for m in i["_c"]["sales"]]                  # (item, sale-in-cents)
    month = [(i, m) for i, m in all_sales if m["sold_at"][:7] == this_month]

    def totals(group):
        return {"count": len(group), "units": sum(m["quantity"] for _, m in group),
                "revenue": to_dollars(sum(m["gross"] for _, m in group)),
                "fees": to_dollars(sum(m["fees"] for _, m in group)),
                "profit": to_dollars(sum(m["profit"] for _, m in group))}

    by_platform = {}
    for i, m in all_sales:
        by_platform.setdefault(m["platform"] or "Unknown", []).append((i, m))

    slim = lambda i: {k: i[k] for k in ("id", "title", "category", "status", "asking_price", "days_in_stock", "cover", "remaining")}
    public_sale = lambda i, m: next(s for s in i["sales"] if s["id"] == m["sale_id"])
    recent = sorted(all_sales, key=lambda im: (im[1]["sold_at"], im[1]["sale_id"]), reverse=True)[:5]
    return {
        "stock": {
            "count": len(stock),
            "units": sum(i["remaining"] for i in stock),
            "cost": to_dollars(sum((i["_c"]["cost"] or 0) * i["remaining"] for i in stock)),
            "asking": to_dollars(sum((i["_c"]["asking"] or 0) * i["remaining"] for i in stock)),
            "by_status": {s: sum(1 for i in items if i["status"] == s) for s in db.STATUSES},
        },
        "listed": {"count": len(listed), "value": to_dollars(sum(listed_price(i) * i["remaining"] for i in listed))},
        "month": totals(month),
        "all_time": totals(all_sales),
        "by_platform": {name: totals(group) for name, group in by_platform.items()},
        "missing_cost": sum(1 for i, _ in all_sales if i["missing_cost"]),
        "stale_count": sum(1 for i in stock if (i["days_in_stock"] or 0) >= stale_days),
        "oldest": [slim(i) for i in sorted(stock, key=lambda i: -(i["days_in_stock"] or 0))[:5]],
        "recent_sales": [dict(slim(i), sale=public_sale(i, m)) for i, m in recent],
    }


def csv_safe(value):
    """Stop spreadsheet apps from running a cell as a formula (=, +, -, @ at the start)."""
    value = "" if value is None else str(value)
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


@app.get("/api/export.csv")
def export_csv():
    with db.session() as conn:
        items = load_items(conn)
        field_labels = [f["label"] for f in rows(conn, "SELECT label FROM fields ORDER BY id")]
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["ID", "Asset tag", "Title", "Category", "Status", "Condition", "Qty", "Units sold", "Remaining", "Cost each", "Other costs each", "Asking each",
                "Min offer", "Serial", "Location", "Date acquired", "Internal notes", "Listing notes", "Total sold", "Shipping paid by buyer", "Fees", "Shipping cost", "Profit"]
               + [csv_safe(label) for label in field_labels])
    for i in items:
        sold = i["sales"]
        spec_by_label = {x["label"]: x["value"] for x in i["spec_text"]}
        w.writerow([i["id"], csv_safe(i["asset_tag"]), csv_safe(i["title"]), csv_safe(i["category"]), i["status"], csv_safe(i["condition"]), i["quantity"],
                    i["units_sold"], i["remaining"], i["cost"] if i["cost"] is not None else "",
                    i["other_cost"] if i["other_cost"] is not None else "",
                    i["asking_price"] if i["asking_price"] is not None else "", i["min_offer"] if i["min_offer"] is not None else "",
                    csv_safe(i["serial"]), csv_safe(i["location"]), i["date_acquired"] or "",
                    csv_safe(i["notes"]), csv_safe(i["listing_notes"]),
                    round(sum(s["sold_price"] for s in sold), 2) if sold else "",
                    round(sum(s["shipping_charged"] for s in sold), 2) if sold else "",
                    round(sum(s["fee_amount"] for s in sold), 2) if sold else "",
                    round(sum(s["shipping_cost"] for s in sold), 2) if sold else "",
                    i["profit_total"] if i["profit_total"] is not None else ""]
                   + [csv_safe(spec_by_label.get(label, "")) for label in field_labels])
    # utf-8-sig: the BOM makes Excel read accents (é, ç) correctly
    return Response(("﻿" + out.getvalue()).encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="flipr-export.csv"'})


@app.get("/api/data-info")
def data_info():
    """Counts and sizes for Settings > Data (handy when checking a backup or an upgrade)."""
    def size(path):
        return os.path.getsize(path) if os.path.isfile(path) else 0
    # the -wal file holds recent writes not yet merged into the main file, so count it too
    db_bytes = size(db.DB_PATH) + size(db.DB_PATH + "-wal")
    photo_bytes = sum(size(os.path.join(db.PHOTO_DIR, n)) for n in os.listdir(db.PHOTO_DIR))
    with db.session() as conn:
        counts = {name: one(conn, f"SELECT COUNT({what}) AS n FROM {name}")["n"]          # copies share photo files: count each file once
                  for name, what in (("items", "*"), ("sales", "*"), ("photos", "DISTINCT filename"))}
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    return {"app_version": APP_VERSION, "schema_version": version, "db_bytes": db_bytes, "photo_bytes": photo_bytes, **counts}


# ------------------------------------------------------------------ CSV import (Settings > Data)
MAX_IMPORT_BYTES = 10 * 1024 * 1024
BASE_TARGETS = [("title", "Title"), ("asset_tag", "Asset tag"), ("category", "Category"), ("status", "Status"), ("condition", "Condition"),
                ("quantity", "Quantity"), ("units_sold", "Units already sold (taken off the quantity)"), ("cost", "Cost each"), ("other_cost", "Other costs each"), ("asking_price", "Asking price each"),
                ("min_offer", "Min offer each"), ("serial", "Serial"), ("location", "Location"),
                ("date_acquired", "Date acquired"), ("notes", "Internal notes"), ("listing_notes", "Listing notes")]
MAX_PER_ROW = 500                                              # most laptops one row can stand for
MAX_REPORTED = 50                                              # per-row problems listed in the report; the rest are only counted


def import_targets(conn):
    """Everything a CSV column can be mapped to: the built-in item columns plus every custom field."""
    fields = rows(conn, "SELECT id, label FROM fields ORDER BY label")
    return ([{"key": k, "label": label, "group": "Item"} for k, label in BASE_TARGETS]
            + [{"key": f"field:{f['id']}", "label": f["label"], "group": "Field"} for f in fields])


def read_csv_upload(upload):
    data = upload.file.read(MAX_IMPORT_BYTES + 1)
    if len(data) > MAX_IMPORT_BYTES:
        raise HTTPException(413, f"The file is larger than {MAX_IMPORT_BYTES // 1024 // 1024} MB.")
    try:
        return ci.read_csv(data)
    except ci.CsvError as e:
        raise HTTPException(400, str(e))


@app.post("/api/import/preview")
def import_preview(file: UploadFile = File(...)):
    """Read the file and suggest which column is which. Nothing is saved."""
    headers, data, _ = read_csv_upload(file)
    with db.session() as conn:
        targets = import_targets(conn)
        categories = rows(conn, "SELECT id, name FROM categories ORDER BY sort, name")
    labels = {t["key"]: t["label"] for t in targets if t["group"] == "Field"}
    return {"headers": headers, "row_count": len(data), "sample": data[:3], "targets": targets, "categories": categories,
            "suggested": ci.suggest_mapping(headers, labels)}


def option_id(conn, list_id, value, made):
    """The option with this text in a dropdown list (any case); added if it does not exist yet. made[0] counts additions."""
    if len(value) > 100:
        raise ci.CsvError(f"'{value[:30]}...' is too long for a dropdown choice (100 characters max)")
    found = one(conn, "SELECT id, archived FROM list_options WHERE list_id=? AND value=?", (list_id, value))
    if found:
        if found["archived"]:
            conn.execute("UPDATE list_options SET archived=0 WHERE id=?", (found["id"],))
        return found["id"]
    last = conn.execute("SELECT COALESCE(MAX(sort), -1) FROM list_options WHERE list_id=?", (list_id,)).fetchone()[0]
    made[0] += 1
    return conn.execute("INSERT INTO list_options (list_id, value, sort) VALUES (?,?,?)", (list_id, value, last + 1)).lastrowid


def run_import(conn, data, numbers, mapping, default_category_id):
    """Insert every usable row (the caller commits, or rolls back for a dry run). Returns the report.
    numbers = the row number in the spreadsheet of each row in data."""
    targets = {t["key"] for t in import_targets(conn)}
    seen = set()
    for t in mapping:
        if t and t not in targets:
            raise HTTPException(400, f"Unknown import column type: {t}")
        if t and t in seen:
            raise HTTPException(400, "Two columns are set to the same thing. Each can be used once.")
        seen.add(t)
    if "title" not in seen:
        raise HTTPException(400, "Choose which column is the Title.")
    col = {t: i for i, t in enumerate(mapping) if t}

    categories = {c["name"].lower(): c["id"] for c in rows(conn, "SELECT id, name FROM categories")}
    if default_category_id is not None:
        need(conn, "SELECT id FROM categories WHERE id=?", (default_category_id,), "Category")
    cat_fields = {}                                            # category id -> {field id: field row}
    for f in rows(conn, CAT_FIELDS_SQL):
        cat_fields.setdefault(f["category_id"], {})[f["id"]] = f
    cond_list = one(conn, "SELECT id FROM lists WHERE name='Condition'")
    existing = {(r["title"].lower(), (r["serial"] or "").strip().lower()) for r in rows(conn, "SELECT title, serial FROM items")}
    own_entry = {c["id"] for c in rows(conn, "SELECT id FROM categories WHERE track_units=1")}
    default_status = get_settings(conn)["default_status"]
    made = [0]                                                 # dropdown choices added on the fly

    report = {"total": 0, "imported": 0, "items_added": 0, "duplicates": [], "duplicate_count": 0, "skipped_sold": 0, "errors": [], "error_count": 0,
              "unknown_categories": {}, "unknown_statuses": {}, "ignored_values": 0, "created_options": 0}

    def problem(n, message):
        report["error_count"] += 1
        if len(report["errors"]) < MAX_REPORTED:
            report["errors"].append({"row": n, "message": message})

    for n, raw in zip(numbers, data):
        report["total"] += 1
        conn.execute("SAVEPOINT import_row")                   # a row counts completely or not at all: no dropdown choices from a row that is left out
        added, choices_before = False, made[0]
        cell = lambda t: ci.clean_cell(raw[col[t]]) if t in col else ""
        try:
            title = cell("title")
            if not title:
                raise ci.CsvError("Title is empty")
            name = cell("category")
            if name:
                category_id = categories.get(name.lower())
                if category_id is None:
                    report["unknown_categories"][name] = report["unknown_categories"].get(name, 0) + 1
                    raise ci.CsvError(f"Category '{name}' does not exist")
            elif default_category_id is not None:
                category_id = default_category_id
            else:
                raise ci.CsvError("No category on this row and no default category chosen")

            status = cell("status").lower()
            if status in ("sold", "shipped"):                  # sales are not imported, and sold/shipped cannot be set by hand
                report["skipped_sold"] += 1
                continue
            if status not in db.MANUAL_STATUSES:
                if status:
                    report["unknown_statuses"][status] = report["unknown_statuses"].get(status, 0) + 1
                status = default_status

            condition_id = None
            if cell("condition") and cond_list:
                condition_id = option_id(conn, cond_list["id"], cell("condition"), made)

            specs = {}
            for target, i in col.items():
                if not target.startswith("field:") or not ci.clean_cell(raw[i]):
                    continue
                field = cat_fields.get(category_id, {}).get(int(target[6:]))
                if field is None:                              # this category does not show that field, so the value has nowhere to go
                    report["ignored_values"] += 1
                    continue
                value, label = ci.clean_cell(raw[i]), field["label"]
                if field["type"] == "dropdown":
                    specs[field["key"]] = option_id(conn, field["list_id"], value, made)
                elif field["type"] == "number":
                    specs[field["key"]] = float(ci.parse_number(value, label, measure=True))
                elif field["type"] == "yesno":
                    specs[field["key"]] = ci.parse_yesno(value, label)
                else:
                    specs[field["key"]] = value[:300]

            # laptops: a row with quantity 3 (serials one per line) becomes 3 items; anything else is one item with a quantity
            serials, quantity = [cell("serial")], ci.parse_int(cell("quantity"), "Quantity")
            quantity = 1 if quantity == "" else quantity       # an empty cell is one piece; a written 0 is none
            quantity -= ci.parse_int(cell("units_sold"), "Units sold") or 0
            if quantity < 1:                                   # all of them are gone
                report["skipped_sold"] += 1
                continue
            if category_id in own_entry:
                if quantity > MAX_PER_ROW:
                    raise ci.CsvError(f"Quantity {quantity} is too much for one row here: every piece becomes its own entry ({MAX_PER_ROW} at most)")
                lines = [x.strip() for x in cell("serial").splitlines() if x.strip()]
                serials, quantity = lines + [""] * (max(quantity, 1) - len(lines)), 1
            new = [x for x in serials if (title.lower(), x.lower()) not in existing]
            if not new:                                        # already in Flipr (same title + serial): skip, so re-importing is safe
                report["duplicate_count"] += 1
                if len(report["duplicates"]) < MAX_REPORTED:
                    report["duplicates"].append({"row": n, "title": title})
                continue

            bodies = [sc.ItemCreate(
                title=title, asset_tag=cell("asset_tag") if k == 0 else None, category_id=category_id, status=status, condition_id=condition_id,
                cost=ci.parse_number(cell("cost"), "Cost"), other_cost=ci.parse_number(cell("other_cost"), "Other costs"), asking_price=ci.parse_number(cell("asking_price"), "Asking price"),
                min_offer=ci.parse_number(cell("min_offer"), "Min offer"), quantity=quantity,
                serial=x, location=cell("location"), notes=cell("notes"), listing_notes=cell("listing_notes"), date_acquired=ci.parse_date(cell("date_acquired")),
                specs=specs) for k, x in enumerate(new)]                     # the row's tag goes to its first laptop
            for body in bodies:
                insert_item(conn, body)
            report["imported"] += 1
            report["items_added"] += len(bodies)
            added = True
        except ci.CsvError as e:
            problem(n, str(e))
        except ValidationError as e:
            problem(n, "; ".join(f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()))
        except HTTPException as e:
            problem(n, str(e.detail))
        finally:
            if not added:
                conn.execute("ROLLBACK TO import_row")
                made[0] = choices_before
            conn.execute("RELEASE import_row")
    report["created_options"] = made[0]
    return report


@app.post("/api/import")
def import_csv(file: UploadFile = File(...), mapping: str = Form(...), default_category_id: str = Form(""), dry_run: str = Form("1")):
    """Import items from a CSV. mapping = JSON list with one target per column ('' = skip). dry_run=1 only reports what would happen."""
    headers, data, numbers = read_csv_upload(file)
    try:
        mapping_list = json.loads(mapping)
        assert isinstance(mapping_list, list) and all(isinstance(m, str) for m in mapping_list) and len(mapping_list) == len(headers)
    except (ValueError, AssertionError):
        raise HTTPException(400, "The column choices do not match the file. Choose the file again.")
    try:
        default_cat = int(default_category_id) if default_category_id else None
    except ValueError:
        raise HTTPException(400, "Invalid default category")
    dry = dry_run != "0"
    conn = db.connect()
    try:
        conn.execute("BEGIN IMMEDIATE")                        # see db.session(write=True)
        report = run_import(conn, data, numbers, mapping_list, default_cat)
        conn.rollback() if dry else conn.commit()              # a dry run does the real work, then undoes it, so the numbers are exact
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return dict(report, dry_run=dry)


def build_backup(folder):
    """Write a full backup zip (consistent database snapshot + every photo) into `folder`; returns the zip path."""
    # sqlite's backup API gives a consistent snapshot even while the app is writing (plain file copy could not).
    snap = os.path.join(folder, "inventory.db")
    src = db.connect()
    dst = sqlite3.connect(snap)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    zip_path = os.path.join(folder, "backup.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(snap, "inventory.db")
        # a small label so a backup says which Flipr made it (restore shows it; nothing depends on it)
        z.writestr("manifest.json", json.dumps({"app_version": APP_VERSION, "schema_version": db.SCHEMA_VERSION,
                                                "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}))
        for name in sorted(os.listdir(db.PHOTO_DIR)):
            full = os.path.join(db.PHOTO_DIR, name)
            # only names restore accepts: a stray .DS_Store (Mac on a network share) would make the whole backup unrestorable
            if PHOTO_NAME.match(name) and os.path.isfile(full):
                z.write(full, "photos/" + name, compress_type=zipfile.ZIP_STORED)   # photos are already compressed
    return zip_path


@app.get("/api/backup.zip")
def backup_zip():
    """Download a full backup: a consistent copy of the database plus every photo, in one zip."""
    tmp = tempfile.mkdtemp(prefix="flipr-backup-")
    try:
        zip_path = build_backup(tmp)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    stamp = datetime.now().strftime("%Y-%m-%d")
    return FileResponse(zip_path, media_type="application/zip", filename=f"flipr-backup-{stamp}.zip",
                        background=BackgroundTask(shutil.rmtree, tmp, True))     # delete the temp folder after sending


# ------------------------------------------------------------------ restore from a backup zip
MAX_RESTORE_BYTES = int(os.environ.get("MAX_RESTORE_MB", "2048")) * 1024 * 1024
SAFETY_KEEP = 5                                                 # how many "before restore" safety copies to keep
PHOTO_NAME = re.compile(r"^[A-Za-z0-9_-]+\.(jpg|jpeg|png|webp)$")
REQUIRED_TABLES = {"items", "sales", "platforms", "categories", "fields", "photos"}


def read_backup(upload_path, work):
    """Check an uploaded backup zip and unpack it into `work`. Returns (db_file, photos_folder, info). Raises 400 if not usable."""
    try:
        z = zipfile.ZipFile(upload_path)
    except zipfile.BadZipFile:
        raise HTTPException(400, "This is not a zip file. Choose a flipr-backup-....zip file.")
    with z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        names = [i.filename for i in infos]
        if "inventory.db" not in names:
            raise HTTPException(400, "This zip has no inventory.db, so it is not a Flipr backup.")
        photos = [i for i in infos if i.filename not in ("inventory.db", "manifest.json")]
        for i in photos:                                        # only photos/<plain name>; blocks ../ tricks and surprises
            folder, _, name = i.filename.partition("/")
            if folder != "photos" or not PHOTO_NAME.match(name):
                raise HTTPException(400, f"Unexpected file in the backup: {i.filename}")
        if sum(i.file_size for i in infos) > MAX_RESTORE_BYTES:
            raise HTTPException(413, "The backup is too large to restore (limit is MAX_RESTORE_MB).")
        db_file = os.path.join(work, "inventory.db")
        photo_dir = os.path.join(work, "photos")
        os.makedirs(photo_dir)
        manifest = {}
        for i in infos:
            if i.filename == "manifest.json":                   # optional (older backups have none); unreadable = ignored
                try:
                    manifest = json.loads(z.read(i)[:65536])
                except (ValueError, zipfile.BadZipFile, zlib.error, EOFError, RuntimeError):      # damaged or password protected too
                    pass
                continue
            target = db_file if i.filename == "inventory.db" else os.path.join(photo_dir, i.filename.split("/", 1)[1])
            try:
                with z.open(i) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError):      # RuntimeError: password protected
                raise HTTPException(400, f"{i.filename} in this zip is damaged or password protected, so nothing was restored.")
    # the database itself must be healthy and not newer than this version of Flipr
    try:
        conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
        try:
            ok = conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("items", "sales")} if REQUIRED_TABLES <= tables else {}
        finally:
            conn.close()
    except sqlite3.DatabaseError:
        raise HTTPException(400, "The database inside this backup is damaged or unreadable.")
    if not ok or not REQUIRED_TABLES <= tables:
        raise HTTPException(400, "The database inside this backup is damaged or incomplete.")
    if version > db.SCHEMA_VERSION:
        raise HTTPException(400, f"This backup is from a newer Flipr (schema v{version}). Update Flipr first, then restore.")
    return db_file, photo_dir, {"items": counts["items"], "sales": counts["sales"], "photos": sum(1 for i in photos if not i.filename.rsplit(".", 1)[0].endswith("_t")), "schema_version": version,
                         "backup_app_version": str(manifest.get("app_version", "")) if isinstance(manifest, dict) else ""}


@app.post("/api/restore")
def restore_backup(file: UploadFile = File(...)):
    """Replace ALL current data (database + photos) with a backup zip. A safety copy of today's data is saved first."""
    work = tempfile.mkdtemp(prefix="flipr-restore-", dir=db.DATA_DIR)      # same disk as the photos folder so the swap is a rename
    try:
        upload_path = os.path.join(work, "upload.zip")
        size = 0
        with open(upload_path, "wb") as out:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_RESTORE_BYTES:
                    raise HTTPException(413, "The file is too large to restore (limit is MAX_RESTORE_MB).")
                out.write(chunk)
        db_file, photo_dir, info = read_backup(upload_path, os.path.join(work, "unpacked"))

        # nothing is touched until the upload is proven good; now keep a way back
        safety_dir = os.path.join(db.DATA_DIR, "safety")
        os.makedirs(safety_dir, exist_ok=True)
        safety = os.path.join(safety_dir, f"before-restore-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip")
        shutil.move(build_backup(work), safety)
        for old in sorted(os.listdir(safety_dir))[:-SAFETY_KEEP]:
            os.remove(os.path.join(safety_dir, old))

        # photos: swap the whole folder by rename; the old one stays until the database is in place too
        old_photos = os.path.join(work, "old-photos")
        os.rename(db.PHOTO_DIR, old_photos)
        try:
            os.rename(photo_dir, db.PHOTO_DIR)
            # database: copy the backup's pages into the live database in one transaction (no file swapping under the WAL)
            src = sqlite3.connect(db_file)
            dst = db.connect()
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
        except Exception:                                       # nothing was restored, so today's photos go back
            if os.path.isdir(db.PHOTO_DIR):
                os.rename(db.PHOTO_DIR, photo_dir)
            os.rename(old_photos, db.PHOTO_DIR)
            raise
        db.init_db()                                              # upgrades an older backup to the current schema
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return dict(info, safety_copy=os.path.relpath(safety, db.DATA_DIR))


# ------------------------------------------------------------------ static UI + photos
app.mount("/photos", StaticFiles(directory=db.PHOTO_DIR), name="photos")
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")


@app.get("/")
def index():
    """The page, with ?v=<last change> on its css/js links so a browser never runs a stale copy after an update."""
    folder = os.path.join(BASE_DIR, "static")
    stamp = int(max(os.path.getmtime(os.path.join(folder, f)) for f in os.listdir(folder) if f.endswith((".html", ".css", ".js"))))
    with open(os.path.join(folder, "index.html"), encoding="utf-8") as f:
        html = re.sub(r'(/static/[\w.-]+\.(?:css|js))"', rf'\1?v={stamp}"', f.read())
    return Response(html, media_type="text/html", headers={"Cache-Control": "no-cache"})
