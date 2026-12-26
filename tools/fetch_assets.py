"""시안의 글꼴과 아이콘을 받아 앱에 넣는다. 한 번만 실행하면 되고, 앱은 인터넷 없이 동작한다."""
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

STATIC = Path(__file__).parent.parent / "pdca" / "static"
ICONS = """view_column_2 chevron_left chevron_right slideshow lightbulb flag calendar_month visibility visibility_off priority_high
add remove edit close arrow_forward check mail done_all check_circle radio_button_unchecked error settings refresh content_copy
download folder_open open_in_new block""".split()


def get(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.read()


def icon(name):
    svg = get(f"https://fonts.gstatic.com/s/i/short-term/release/materialsymbolsoutlined/{name}/default/24px.svg").decode()
    return name, re.search(r'<path d="([^"]+)"', svg)[1]


with ThreadPoolExecutor(8) as pool:
    paths = dict(pool.map(icon, ICONS))
(STATIC / "icons.js").write_text("// Material Symbols Outlined (Google, Apache License 2.0). tools/fetch_assets.py가 만든다.\nexport default "
                                 + json.dumps(paths, indent=1) + ";\n", encoding="utf-8", newline="\n")
base = "https://raw.githubusercontent.com/google/fonts/main/ofl/"
for url, name in ((base + "ibmplexmono/IBMPlexMono-Medium.ttf", "IBMPlexMono-Medium.ttf"),
                  (base + "notosanskr/NotoSansKR%5Bwght%5D.ttf", "NotoSansKR.ttf"),
                  (base + "ibmplexmono/OFL.txt", "OFL-IBMPlexMono.txt"), (base + "notosanskr/OFL.txt", "OFL-NotoSansKR.txt")):
    (STATIC / name).write_bytes(get(url))
