"""Guards for UI consistency: the front end uses one icon set, one confirm dialog and no inline styles.
These are plain text scans of static/ - cheap, and they stop the old mixed-emoji / native-confirm look creeping back."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from money import percent_of, to_cents

STATIC = Path(__file__).resolve().parent.parent / "static"
UI_FILES = ["app.js", "settings.js", "labels.js", "index.html"]

# emoji, dingbats (check marks, stars, crosses), geometric glyphs and the fullwidth plus - use icon() instead
GLYPHS = re.compile("[\U0001F000-\U0001FAFF☀-➿■-◿⭐＋]")


def read(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_no_emoji_or_symbol_glyphs_in_ui():
    for name in UI_FILES:
        found = sorted(set(GLYPHS.findall(read(name))))
        assert not found, f"{name}: use icon() instead of glyphs {found}"


def test_no_native_confirm_dialogs():
    for name in ["app.js", "settings.js", "labels.js"]:
        # confirmModal( / confirmDelete( are fine; the browser's confirm( is not
        assert not re.search(r"(?<![\w.])confirm\(", re.sub(r"/\*.*?\*/", "", read(name), flags=re.S)), \
            f"{name}: use confirmModal() / confirmDelete() instead of confirm()"


def test_no_inline_styles_in_js():
    for name in ["app.js", "settings.js", "labels.js"]:
        # `style: 'currency'` (Intl.NumberFormat) is the only legitimate use of the word
        hits = [m for m in re.findall(r"\bstyle:\s*[^,}]+", read(name)) if "currency" not in m]
        assert not hits, f"{name}: put styles in style.css, not inline: {hits}"


def test_every_nav_icon_exists():
    names = set(re.findall(r'data-icon="([\w-]+)"', read("index.html")))
    icons = set(re.findall(r"^\s+'?([\w-]+)'?:\s*'M", read("app.js"), flags=re.M))
    assert names and names <= icons, f"missing icons: {names - icons}"


def test_every_icon_used_in_js_is_defined():
    icons = set(re.findall(r"^\s+'?([\w-]+)'?:\s*'M", read("app.js"), flags=re.M))
    used = set(re.findall(r"icon\('([\w-]+)'", read("app.js") + read("settings.js") + read("labels.js")))
    assert used <= icons, f"icon() called with unknown names: {used - icons}"


def test_every_script_in_static_is_loaded_by_the_page():
    page = read("index.html")
    for js in STATIC.glob("*.js"):
        assert f'src="/static/{js.name}"' in page, f"{js.name} is not loaded by index.html"


def test_label_sizes_have_matching_css():
    css = read("style.css")
    for key in re.findall(r"^\s+(\w+): \{ name:", read("labels.js"), flags=re.M):
        assert f".lp-{key}" in css, f"labels.js size '{key}' has no .lp-{key} rule in style.css"


def test_photos_upload_one_request_per_file():
    # a proxy size cap ("content too large") must not block a batch: each photo goes in its own request
    js = read("app.js")
    body = js[js.index("async function uploadPhotos"):]
    body = body[:body.index("\n}\n")]
    assert "for (const f of files)" in body and "fd.append('files', f)" in body
    assert "files.forEach" not in body


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_today_is_the_local_date_in_the_evening():
    # Dec 31, 8:30 pm in Toronto is already Jan 1 in UTC: a sale saved then belongs to the old year
    line = re.search(r"^const today = .*$", read("app.js"), flags=re.M).group(0)
    code = "const Real = Date; globalThis.Date = class extends Real { constructor() { super('2026-12-31T20:30:00-05:00'); } };\n" + line + "\nconsole.log(today());"
    out = subprocess.run(["node", "-e", code], env={**os.environ, "TZ": "America/Toronto"}, capture_output=True, text=True, check=True).stdout
    assert out.strip() == "2026-12-31"


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_the_fee_preview_rounds_like_the_server():
    # the sale window shows the fee before saving: it has to be the same cent the server saves (10.50 at 13% + 0.30 showed 1.66, saved 1.67)
    lines = [re.search(rf"^const {name} = .*$", read("app.js"), flags=re.M).group(0) for name in ("num", "feeFor")]
    cases = [(10.50, 0, 13, 0.30), (720.38, 6.57, 10, 0.30), (128.95, 4.20, 10, 0.30), (1606.08, 28.92, 8.7, 0.30), ("100", "10", "13", "0.30")]
    code = "\n".join(lines) + f"\nconsole.log(JSON.stringify({json.dumps(cases)}.map((c) => feeFor(...c))));"
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout
    expected = [(percent_of(to_cents(s) + to_cents(c), float(p)) + to_cents(f)) / 100 for s, c, p, f in cases]
    assert json.loads(out) == expected


def test_the_manifest_is_fetched_with_the_login():
    # without this the browser asks for the manifest without the password, gets 401, and the app can't be installed properly
    assert re.search(r'<link rel="manifest"[^>]*crossorigin="use-credentials"', read("index.html"))


def test_a_new_dropdown_field_shows_its_options_box_right_away():
    # Dropdown is preselected, so no "change" event opens the box: it has to be set once when the form is built
    js = read("settings.js")
    body = js[js.index("function addFieldForm"):js.index("function categoriesTab")]
    assert re.search(r"^  sync\(\);", body, flags=re.M)


def test_an_emptied_fee_total_previews_the_calculated_fee():
    # the server calculates the fee when the box is empty, so the preview must not count it as no fee
    assert "const fee = v.fee_amount === '' ? feeFor(" in read("app.js")


def test_enter_in_a_dropdown_takes_the_exact_choice():
    # "SATA" sorts after "M.2 SATA", which also matches: Enter must not take the first match then
    assert "shown.findIndex((s) => s.el.textContent.toLowerCase() === typed)" in read("app.js")


def test_the_dropdown_choices_are_spread_into_the_page():
    # the browser's own append() writes an array as the text "[object HTMLDivElement],..." (h() would flatten it)
    assert "...all.map((o, n) => {" in read("settings.js")


def test_settings_edits_reload_what_the_item_form_uses():
    # without this the form keeps the old names, and "Auto" puts them into the title until the app is reloaded
    js = read("settings.js")
    assert js.count("toast('Renamed'); await loadMeta()") == 2
    assert js.count("toast('Saved'); await loadMeta()") >= 3
    assert "{ in_title: e.target.checked }); await loadMeta();" in js


def test_a_failed_photo_is_not_hidden_by_the_next_message():
    # toast() replaces the message on screen, so after "photos failed" no other toast may follow
    js = read("app.js")
    body = js[js.index("const created = await api('POST', '/api/items', body);"):]
    body = body[:body.index("if (another) route();")]
    assert "problems.push('photos failed: ' + e.message)" in body and "if (problems.length) toast('Item added, but ' + problems.join('; '), true); else toast(" in body
    assert body.count("toast(") == 2


def test_photos_waiting_for_a_new_item_are_not_dropped_without_asking():
    # they are only uploaded by "Save item", so leaving the page must ask first
    assert "if (!item) { pending.push(...files); S.dirty = true;" in read("app.js")


def test_a_saved_new_item_cannot_be_added_again_after_a_failed_reload():
    # an error after the item was created would leave the filled-in form up, and a second click would add it twice
    assert "await loadMeta().catch(() => {});                // the item exists by now" in read("app.js")


def test_a_phone_page_cannot_be_pushed_wider_than_the_screen():
    # "1fr" alone grows with its content; minmax(0, 1fr) does not (the item page was 483 px wide on a 390 px phone)
    assert "@media (max-width: 1000px) { .cols { grid-template-columns: minmax(0, 1fr); }" in read("style.css")
