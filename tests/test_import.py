"""CSV import: column suggestions, cell parsing, dry run vs real run, duplicates and bad rows."""
import json

import pytest

import csv_import as ci


# ---------------------------------------------------------------- pure helpers
def test_suggest_mapping_uses_synonyms_and_field_labels_once_each():
    headers = ["Item", "Qty", "Paid", "Price", "Brand", "Cost", "Whatever"]
    got = ci.suggest_mapping(headers, {"field:3": "Brand"})
    assert got == ["title", "quantity", "cost", "asking_price", "field:3", "", ""]       # "Cost" is not offered twice


def test_read_csv_handles_semicolons_bom_and_ragged_rows():
    data = "﻿title;cost\nA;1\nB\n\n".encode("utf-8")
    headers, rows, numbers = ci.read_csv(data)
    assert headers == ["title", "cost"] and rows == [["A", "1"], ["B", ""]] and numbers == [2, 3]


def test_read_csv_counts_blank_lines_so_row_numbers_match_the_spreadsheet():
    assert ci.read_csv(b'title,notes\n\nA,"two\nlines"\n,\nB,\n')[2] == [3, 5]          # a cell with two lines is still one row


def test_read_csv_reads_old_mac_line_ends_and_explains_a_broken_file():
    assert ci.read_csv(b"title,cost\rA,1\rB,2\r")[1] == [["A", "1"], ["B", "2"]]
    with pytest.raises(ci.CsvError, match="missing closing quote"):
        ci.read_csv(b'title,cost\nA,"' + b"x" * 200_000)


def test_read_csv_falls_back_to_windows_1252():
    headers, rows, _ = ci.read_csv("title,notes\nCafé,é\n".encode("cp1252"))
    assert rows[0] == ["Café", "é"]


@pytest.mark.parametrize("bad", [b"", b"title\n", b"   \n"])
def test_read_csv_rejects_empty_files(bad):
    with pytest.raises(ci.CsvError):
        ci.read_csv(bad)


def test_cell_parsers():
    assert ci.parse_number("$1,234.50", "Cost") == "1234.50"
    assert ci.parse_number("", "Cost") == ""
    assert ci.parse_number("12 CAD", "Cost") == "12"
    with pytest.raises(ci.CsvError):
        ci.parse_number("abc", "Cost")
    with pytest.raises(ci.CsvError):
        ci.parse_number("-5", "Cost")
    assert ci.parse_int("3.0", "Qty") == 3
    with pytest.raises(ci.CsvError):
        ci.parse_int("2.5", "Qty")
    assert ci.parse_date("2026-03-04") == "2026-03-04"
    assert ci.parse_date("3/4/2026") == "2026-03-04"                                    # month first
    with pytest.raises(ci.CsvError):
        ci.parse_date("2026-02-31")
    with pytest.raises(ci.CsvError):
        ci.parse_date("next week")
    assert ci.clean_cell("'=HYPERLINK(1)") == "=HYPERLINK(1)"                           # undo Flipr's formula protection
    assert ci.clean_cell("'quoted") == "'quoted"
    assert ci.parse_yesno("Yes", "x") is True and ci.parse_yesno("no", "x") is False and ci.parse_yesno("", "x") is None


@pytest.mark.parametrize("text, expected", [
    ("12,50", "12.50"), ("12,5", "12.5"), ("1 234,50 $", "1234.50"), ("1.234,50", "1234.50"), ("1250,99", "1250.99"),     # decimal comma
    ("1,234", "1234"), ("1,234,567.89", "1234567.89"), ("1234.50", "1234.50"),                                          # thousands comma
])
def test_a_decimal_comma_is_not_read_as_thousands(text, expected):
    assert ci.parse_number(text, "Cost") == expected


@pytest.mark.parametrize("text", ["1,2345", "12,34,56", "1,23.45", ","])
def test_unclear_commas_are_refused_instead_of_guessed(text):
    with pytest.raises(ci.CsvError):
        ci.parse_number(text, "Cost")


@pytest.mark.parametrize("text", ["1.234", "12.345", "1.234.567"])
def test_a_dot_and_three_digits_is_refused_for_money_but_fine_for_a_measure(text):
    with pytest.raises(ci.CsvError, match="unclear"):
        ci.parse_number(text, "Cost")
    with pytest.raises(ci.CsvError):
        ci.parse_int(text, "Quantity")
    assert ci.parse_number("1.234", "Weight", measure=True) == "1.234"
    assert ci.parse_number("0.125", "Cost") == "0.125" and ci.parse_number("1234.500", "Cost") == "1234.500"


# ---------------------------------------------------------------- API
def upload(client, text, mapping, dry_run, default_category_id=""):
    return client.post("/api/import", files={"file": ("old.csv", text.encode(), "text/csv")},
                       data={"mapping": json.dumps(mapping), "default_category_id": str(default_category_id), "dry_run": "1" if dry_run else "0"})


def titles(client):
    return [i["title"] for i in client.get("/api/items").json()]


def test_preview_suggests_columns_and_lists_targets(client, meta):
    r = client.post("/api/import/preview", files={"file": ("old.csv", b"Name,Qty,Paid,Brand\nX,1,5,Dell\n", "text/csv")})
    assert r.status_code == 200
    d = r.json()
    assert d["headers"] == ["Name", "Qty", "Paid", "Brand"] and d["row_count"] == 1
    assert d["suggested"][:3] == ["title", "quantity", "cost"]
    assert d["suggested"][3].startswith("field:")                                       # "Brand" matched the Brand field
    assert {"key": "title", "label": "Title", "group": "Item"} in d["targets"]


def test_dry_run_reports_but_saves_nothing_then_real_run_saves(client, laptop):
    csv_text = "Name,Qty,Paid,Ask,Status\nImport A,2,$10.50,\"1,200.00\",listed\nImport B,1,5,,\n"
    mapping = ["title", "quantity", "cost", "asking_price", "status"]
    before = len(titles(client))
    dry = upload(client, csv_text, mapping, True, laptop["id"])
    assert dry.status_code == 200, dry.text
    assert dry.json()["dry_run"] is True and dry.json()["imported"] == 2
    assert len(titles(client)) == before                                                # nothing saved

    real = upload(client, csv_text, mapping, False, laptop["id"]).json()
    assert real["imported"] == 2 and real["error_count"] == 0
    items = client.get("/api/items").json()
    a = [i for i in items if i["title"] == "Import A"]
    assert len(a) == 2 and real["items_added"] == 3                                     # laptops: quantity 2 = two entries
    assert {(i["quantity"], i["cost"], i["asking_price"], i["status"]) for i in a} == {(1, 10.5, 1200.0, "listed")}
    assert next(i for i in items if i["title"] == "Import B")["status"] == "acquired"                                    # blank status -> the default status setting


def test_importing_the_same_file_again_skips_duplicates(client, laptop):
    csv_text = "title,serial\nDup Laptop,SN1\nDup Laptop,SN2\nNo Serial Thing,\n"
    mapping = ["title", "serial"]
    assert upload(client, csv_text, mapping, False, laptop["id"]).json()["imported"] == 3
    again = upload(client, csv_text, mapping, False, laptop["id"]).json()
    assert again["imported"] == 0 and again["duplicate_count"] == 3
    assert again["duplicates"][0]["title"] == "Dup Laptop"


def test_same_title_twice_in_one_file_is_kept(client, laptop):
    r = upload(client, "title\nTwin Cable\nTwin Cable\n", ["title"], False, laptop["id"]).json()
    assert r["imported"] == 2                                                           # two lots of the same thing are legitimate


def test_bad_rows_are_reported_and_good_rows_still_import(client, laptop):
    csv_text = "title,category,cost,date\nGood row,Laptop,5,2026-01-02\n,Laptop,5,\nBad cost,Laptop,abc,\nBad cat,Spaceship,5,\nBad date,Laptop,5,someday\n"
    r = upload(client, csv_text, ["title", "category", "cost", "date_acquired"], False).json()
    assert r["imported"] == 1 and r["error_count"] == 4
    messages = {e["row"]: e["message"] for e in r["errors"]}
    assert "Title is empty" in messages[3] and "not a number" in messages[4]
    assert "does not exist" in messages[5] and "not understood" in messages[6]
    assert r["unknown_categories"] == {"Spaceship": 1}
    assert "Good row" in titles(client)


def test_sold_rows_are_skipped_and_unknown_status_gets_the_default(client, laptop):
    csv_text = "title,status\nSold thing,Sold\nShipped thing,shipped\nWeird status,In the garage\n"
    r = upload(client, csv_text, ["title", "status"], False, laptop["id"]).json()
    assert r["skipped_sold"] == 2 and r["imported"] == 1
    assert r["unknown_statuses"] == {"in the garage": 1}
    assert "Sold thing" not in titles(client)


def test_a_written_quantity_of_zero_is_not_imported_as_one_piece(client, laptop):
    r = upload(client, "title,qty\nAll gone,0\nBlank means one,\n", ["title", "quantity"], False, laptop["id"]).json()
    assert r["imported"] == 1 and r["skipped_sold"] == 1
    assert "All gone" not in titles(client) and "Blank means one" in titles(client)


def test_custom_field_values_and_dropdown_choices(client, meta, laptop):
    brand = next(f for f in meta["fields"] if f["label"] == "Brand")
    assert laptop["id"] in brand["category_ids"]
    key = f"field:{brand['id']}"
    r = upload(client, "title,Brand,Condition\nBrand test,Zorblax,Good\n", ["title", key, "condition"], False, laptop["id"]).json()
    assert r["imported"] == 1 and r["created_options"] == 1                             # Zorblax is new, Good already exists
    item = next(i for i in client.get("/api/items").json() if i["title"] == "Brand test")
    assert item["condition"] == "Good"
    assert any(s["value"] == "Zorblax" for s in item["spec_text"])


def test_values_for_fields_the_category_does_not_show_are_counted_not_lost_silently(client, meta, laptop):
    unused = next((f for f in meta["fields"] if laptop["id"] not in f["category_ids"]), None)
    if unused is None:
        pytest.skip("every field is on Laptop in the seed data")
    r = upload(client, "title,x\nIgnore test,hello\n", ["title", f"field:{unused['id']}"], False, laptop["id"]).json()
    assert r["imported"] == 1 and r["ignored_values"] == 1


def test_mapping_mistakes_are_rejected(client, laptop):
    text = "a,b\n1,2\n"
    assert upload(client, text, ["", ""], True, laptop["id"]).status_code == 400            # no title column
    assert upload(client, text, ["title", "title"], True, laptop["id"]).status_code == 400   # same target twice
    assert upload(client, text, ["title", "nonsense"], True, laptop["id"]).status_code == 400
    assert upload(client, text, ["title"], True, laptop["id"]).status_code == 400            # wrong number of columns
    assert upload(client, text, ["title", ""], True, 999999).status_code == 404              # unknown default category


def test_row_without_category_needs_a_default(client):
    r = upload(client, "title\nNo cat\n", ["title"], True).json()
    assert r["imported"] == 0 and "no default category" in r["errors"][0]["message"]


def test_flipr_own_export_round_trips(client, ram):
    client.post("/api/items", json={"title": "Round trip =cmd", "category_id": ram["id"], "cost": 12, "asking_price": 40, "quantity": 3, "serial": "RT-1"})
    export = client.get("/api/export.csv").content
    p = client.post("/api/import/preview", files={"file": ("e.csv", export, "text/csv")}).json()
    mapping = p["suggested"]
    assert "title" in mapping and "category" in mapping and "cost" in mapping and "quantity" in mapping
    # the item is already there, so a re-import finds it as a duplicate instead of doubling it
    r = client.post("/api/import", files={"file": ("e.csv", export, "text/csv")},
                    data={"mapping": json.dumps(mapping), "default_category_id": "", "dry_run": "1"}).json()
    assert r["duplicate_count"] >= 1


def test_import_requires_password(client, monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "s3cret")
    assert client.post("/api/import/preview", files={"file": ("a.csv", b"a\n1\n", "text/csv")}).status_code == 401


def test_oversized_file_is_refused(client, monkeypatch):
    import main
    monkeypatch.setattr(main, "MAX_IMPORT_BYTES", 10)
    r = client.post("/api/import/preview", files={"file": ("a.csv", b"title\n" + b"x" * 50, "text/csv")})
    assert r.status_code == 413


# ---------------------------------------------------------------- one entry per laptop
def test_a_laptop_row_with_several_serials_becomes_several_entries(client, laptop, ram):
    csv_text = 'title,category,qty,serial,tag\nFleet import,Laptop,3,"IM-1\nIM-2",ZZ-IMP-1\nDDR4 import,RAM,3,,\n'
    mapping = ["title", "category", "quantity", "serial", "asset_tag"]
    r = upload(client, csv_text, mapping, False).json()
    assert (r["imported"], r["items_added"], r["error_count"]) == (2, 4, 0)
    items = client.get("/api/items").json()
    fleet = sorted((i for i in items if i["title"] == "Fleet import"), key=lambda i: i["id"])
    assert [(i["serial"], i["quantity"]) for i in fleet] == [("IM-1", 1), ("IM-2", 1), ("", 1)]
    assert fleet[0]["asset_tag"] == "ZZ-IMP-1" and len({i["asset_tag"] for i in fleet}) == 3
    assert [i["quantity"] for i in items if i["title"] == "DDR4 import"] == [3]         # RAM stays one entry
    again = upload(client, csv_text, mapping, False).json()
    assert again["items_added"] == 0 and again["duplicate_count"] == 2                  # an old export can be imported again safely


def test_one_row_cannot_flood_the_stock_with_laptops(client, laptop):
    r = upload(client, "title,qty\nToo many,501\n", ["title", "quantity"], False, laptop["id"]).json()
    assert r["items_added"] == 0 and r["error_count"] == 1 and "too much" in r["errors"][0]["message"]


# ---------------------------------------------------------------- a row counts completely or not at all
def choices(client, name):
    return {o["value"]: o["archived"] for l in client.get("/api/meta").json()["lists"] if l["name"] == name for o in l["options"]}


def test_rows_that_are_left_out_add_no_dropdown_choices(client, meta, laptop):
    brand = next(f for f in meta["fields"] if f["label"] == "Brand")
    mapping = ["title", f"field:{brand['id']}", "cost"]
    assert upload(client, "title,Brand,cost\nHere already,HP,5\n", mapping, False, laptop["id"]).json()["imported"] == 1
    r = upload(client, "title,Brand,cost\nBad cost,Ghostbrand,abc\nHere already,Dupbrand,5\nFine,Realbrand,5\n", mapping, False, laptop["id"]).json()
    assert (r["imported"], r["error_count"], r["duplicate_count"], r["created_options"]) == (1, 1, 1, 1)
    assert "Realbrand" in choices(client, "Brand") and not {"Ghostbrand", "Dupbrand"} & set(choices(client, "Brand"))


def test_a_row_that_fails_halfway_leaves_no_laptops_behind(client, laptop):
    csv_text = 'title,qty,serial,tag\nHalf row,2,"HR-1\n' + "x" * 301 + '",\n'
    r = upload(client, csv_text, ["title", "quantity", "serial", "asset_tag"], False, laptop["id"]).json()
    assert r["items_added"] == 0 and r["error_count"] == 1 and "Half row" not in titles(client)


def test_row_numbers_in_the_report_match_the_spreadsheet(client, laptop):
    r = upload(client, "title,cost\n\n\nWrong price,abc\n", ["title", "cost"], True, laptop["id"]).json()
    assert r["errors"][0]["row"] == 4


def test_old_mac_file_does_not_crash_the_import(client, laptop):
    r = client.post("/api/import/preview", files={"file": ("mac.csv", b"title,cost\rMac row,5\r", "text/csv")})
    assert r.status_code == 200 and r.json()["row_count"] == 1
    r = client.post("/api/import/preview", files={"file": ("big.csv", b'title\n"' + b"x" * 200_000, "text/csv")})
    assert r.status_code == 400 and "closing quote" in r.json()["detail"]


def test_units_already_sold_do_not_come_back(client, ram):
    csv_text = "title,Qty,Units sold\nPartly sold RAM,10,3\nAll sold RAM,4,4\nUntouched RAM,2,0\n"
    p = client.post("/api/import/preview", files={"file": ("e.csv", csv_text.encode(), "text/csv")}).json()
    assert p["suggested"] == ["title", "quantity", "units_sold"]
    r = upload(client, csv_text, p["suggested"], False, ram["id"]).json()
    assert r["imported"] == 2 and r["skipped_sold"] == 1
    left = {i["title"]: i["quantity"] for i in client.get("/api/items").json()}
    assert left["Partly sold RAM"] == 7 and left["Untouched RAM"] == 2 and "All sold RAM" not in left
