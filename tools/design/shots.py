"""Dizayn tekshiruvi: sahifani 360/390/430 px da, yorug' va qorong'i mavzuda, bezak yoqilgan/o'chiq holda skrinshot qiladi.
Ishlatish:  python tools/design/shots.py [sahifa.html] [chiqish_papkasi]
  sahifa:  tools/design/gallery.html (standart) yoki app/web/*.html (API so'rovlari mock qilinadi: tools/design/mock.json)
Brauzerda /o/theme.css va /o/theme.js ham mahalliy fayldan beriladi."""
import functools
import http.server
import json
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
WIDTHS = (360, 390, 430)


def serve() -> http.server.ThreadingHTTPServer:
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
    h.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def main() -> None:
    srv = serve(); base = f"http://127.0.0.1:{srv.server_port}/"
    page_arg = sys.argv[1] if len(sys.argv) > 1 else "tools/design/gallery.html"
    out = Path(sys.argv[2] if len(sys.argv) > 2 else "/tmp/shots"); out.mkdir(parents=True, exist_ok=True)
    page_path = (ROOT / page_arg).resolve(); stem = page_path.stem
    mock_file = ROOT / "tools/design/mock.json"
    mock = json.loads(mock_file.read_text(encoding="utf-8")) if mock_file.exists() else {}
    css = (ROOT / "app/web/theme.css").read_text(encoding="utf-8"); js = (ROOT / "app/web/theme.js").read_text(encoding="utf-8")
    with sync_playwright() as p:
        b = p.chromium.launch()
        for theme in ("light", "dark"):
            for season in (True, False):
                for w in WIDTHS:
                    ctx = b.new_context(viewport={"width": w, "height": 780}, device_scale_factor=2, color_scheme=theme)
                    pg = ctx.new_page(); errs = []
                    pg.on("pageerror", lambda e: errs.append(str(e)))
                    pg.route("**/o/theme.css", lambda r: r.fulfill(body=css, content_type="text/css"))
                    body_js = f"window.ELNUR_SEASON={str(season).lower()};\n" + js
                    pg.route("**/o/theme.js", lambda r, q=None, b=body_js: r.fulfill(body=b, content_type="application/javascript"))
                    pg.route("**/telegram.org/**", lambda r: r.fulfill(body="", content_type="application/javascript"))
                    pg.route("**/fonts.googleapis.com/**", lambda r: r.abort())
                    pg.route("**/o/api/**", lambda r: r.fulfill(body=json.dumps(mock.get(r.request.url.split("/o/api/")[1].split("?")[0], {"ok": False, "error": "mock yo'q"})), content_type="application/json"))
                    pg.goto(base + str(page_path.relative_to(ROOT))); pg.wait_for_timeout(400)
                    name = f"{stem}_{theme}_{'ny' if season else 'plain'}_{w}.png"
                    pg.screenshot(path=str(out / name), full_page=(w == 390))
                    if errs:
                        print("JS xato:", name, errs[:2])
                    ctx.close()
        b.close()
    srv.shutdown()
    print("tayyor:", out)


if __name__ == "__main__":
    main()
