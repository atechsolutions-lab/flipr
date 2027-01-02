"""CSV import helpers: read a spreadsheet export and turn its cells into clean values.

Pure functions only (no database), so they are easy to test. main.py does the database work.
"""
import csv
import io
import re
from datetime import date

MAX_ROWS = 5000

# Column names people use in their old trackers -> the Flipr field they most likely mean.
# Headers are compared after lower-casing and dropping everything that is not a letter or digit.
SYNONYMS = {
    "title": ["title", "name", "item", "itemname", "product", "description", "itemdescription"],
    "asset_tag": ["assettag", "assetid", "asset", "tagid"],
    "category": ["category", "type", "itemtype", "kind"],
    "status": ["status", "state"],
    "condition": ["condition", "grade"],
    "quantity": ["quantity", "qty", "units", "count"],
    "units_sold": ["unitssold", "qtysold", "quantitysold"],
    "cost": ["cost", "costeach", "paid", "purchaseprice", "buyprice", "boughtfor", "unitcost"],
    "other_cost": ["othercost", "othercosts", "othercostseach", "partscost", "repaircost", "repairs"],
    "asking_price": ["askingprice", "asking", "askingeach", "price", "listprice", "listingprice", "sellprice", "askprice"],
    "min_offer": ["minoffer", "minimumoffer", "lowestoffer", "floor"],
    "serial": ["serial", "serialnumber", "sn", "serialno"],
    "location": ["location", "bin", "shelf", "storage"],
    "date_acquired": ["dateacquired", "acquired", "date", "purchased", "datepurchased", "purchasedate"],
    "notes": ["notes", "note", "internalnotes", "internalnote", "comments", "comment", "remarks"],
    "listing_notes": ["listingnotes", "listingnote"],
}


class CsvError(ValueError):
    """The file or a cell is not usable. The message is shown to the user as-is."""


def norm(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def decode(data):
    """Excel saves CSV as UTF-8 with a BOM or as Windows-1252; try both."""
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise CsvError("Could not read the file's text encoding. Save it as CSV (UTF-8) and try again.")


def read_csv(data):
    """Bytes -> (headers, rows, row numbers in the spreadsheet). Detects , ; or tab as the separator. Blank lines are dropped but counted."""
    text = decode(data)
    if not text.strip():
        raise CsvError("The file is empty.")
    first_line = re.split(r"[\r\n]", text.lstrip(), maxsplit=1)[0]
    delimiter = max(",;\t", key=lambda d: first_line.count(d))       # the separator used most in the header line wins (comma on a tie)
    try:                                                              # newline="": also reads the line ends of old Mac files
        numbered = [(n, r) for n, r in enumerate(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter), start=1) if any(c.strip() for c in r)]
    except csv.Error as e:                                            # e.g. a cell of more than 131,072 characters (often a missing closing quote)
        raise CsvError(f"The file could not be read as CSV ({e}). Check it for a missing closing quote.")
    if len(numbered) < 2:
        raise CsvError("The file needs a header row and at least one data row.")
    headers = [h.strip() for h in numbered[0][1]]
    rows = [r for _, r in numbered[1:]]
    if len(rows) > MAX_ROWS:
        raise CsvError(f"The file has {len(rows)} rows; the limit is {MAX_ROWS} per import. Split it into smaller files.")
    width = len(headers)
    return headers, [(r + [""] * width)[:width] for r in rows], [n for n, _ in numbered[1:]]       # ragged rows are padded / trimmed to the header width


def suggest_mapping(headers, field_labels):
    """One target per column, '' when nothing matches. Each target is suggested for at most one column.
    field_labels: {'field:7': 'Brand', ...} for the custom fields."""
    lookup = {}
    for target, names in SYNONYMS.items():
        for name in names:
            lookup.setdefault(name, target)
    for target, label in field_labels.items():
        lookup[norm(label)] = target                                   # an exact field label beats a generic synonym
    used, out = set(), []
    for header in headers:
        target = lookup.get(norm(header), "")
        if target in used:
            target = ""
        if target:
            used.add(target)
        out.append(target)
    return out


def clean_cell(value):
    """Trim, and undo the leading ' that Flipr's own export adds in front of = + - @ (formula protection)."""
    value = (value or "").strip()
    if len(value) > 1 and value[0] == "'" and value[1] in "=+-@":
        value = value[1:]
    return value


def parse_number(text, what, measure=False):
    """'$1,234.50' -> '1234.50' and '1 234,50 $' -> '1234.50'. Returns '' for a blank cell.
    A comma is a thousands separator when three digits follow it, and a decimal comma when one or two do.
    1.234 can mean 1234 or 1.234, so it is refused, except for a measure (measure=True: a weight, a screen size), where it is 1.234.
    Raises CsvError for anything else: refusing a price is better than importing it 100 times too high."""
    text = clean_cell(text)
    if text == "":
        return ""
    stripped = re.sub(r"[\s$€£]", "", text)
    if stripped.upper().endswith(("CAD", "USD", "EUR", "GBP", "AUD")):
        stripped = stripped[:-3]
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", stripped):               # 1,234 or 1,234.50
        stripped = stripped.replace(",", "")
    elif re.fullmatch(r"(\d+|\d{1,3}(\.\d{3})+),\d{1,2}", stripped):       # 12,50 or 1.234,50
        stripped = stripped.replace(".", "").replace(",", ".")
    elif not measure and re.fullmatch(r"[1-9]\d{0,2}(\.\d{3})+", stripped):
        raise CsvError(f"{what} '{text}' is unclear. Write it without thousands separators, for example {stripped.replace('.', '')}.00")
    if not re.fullmatch(r"\d+(\.\d+)?", stripped):
        raise CsvError(f"{what} '{text}' is not a number")
    return stripped


def parse_int(text, what):
    number = parse_number(text, what)
    if number == "":
        return ""
    value = float(number)
    if value != int(value):
        raise CsvError(f"{what} '{text}' must be a whole number")
    return int(value)


def parse_date(text):
    """YYYY-MM-DD (also with / or .) or month-first M/D/YYYY -> 'YYYY-MM-DD'. Returns '' for a blank cell."""
    text = clean_cell(text)
    if text == "":
        return ""
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if m:
        y, mo, d = (int(x) for x in m.groups())
    else:
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)           # 03/04/2026 is read as March 4 (month first)
        if not m:
            raise CsvError(f"Date '{text}' is not understood. Use YYYY-MM-DD, for example 2026-03-04.")
        mo, d, y = (int(x) for x in m.groups())
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        raise CsvError(f"Date '{text}' does not exist")


def parse_yesno(text, what):
    text = clean_cell(text).lower()
    if text in ("", ):
        return None
    if text in ("yes", "y", "true", "1", "x", "✓"):
        return True
    if text in ("no", "n", "false", "0"):
        return False
    raise CsvError(f"{what} '{text}' should be yes or no")
