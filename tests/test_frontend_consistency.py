"""Guards for UI consistency: the front end uses one icon set, one confirm dialog and no inline styles.
These are plain text scans of static/ - cheap, and they stop the old mixed-emoji / native-confirm look creeping back."""
import re
from pathlib import Path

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
