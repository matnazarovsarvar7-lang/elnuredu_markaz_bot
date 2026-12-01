"""Dizayn tekshiruvi (Playwright). Sahifani 360/390/430 px da, yorug'/qorong'i mavzuda, bezak yoqilgan/o'chiq holda suratga oladi.
Ishlatish:  python tools/design/shots.py [sahifa] [chiqish_papkasi]
  sahifa: tools/design/gallery.html (standart) yoki app/web/<nom>.html.
  API javoblari: tools/design/mock/<nom>.json = {"api": {"home": {...}}, "views": {"home": "", "exams": "go('exams')"}}
  views: nom -> sahifada bajariladigan JS (ko'rinishni almashtirish). Telegram WebApp soxta (initData='mock').
Brauzerda /o/theme.css va /o/theme.js mahalliy fayldan beriladi."""
import functools
import http.server
import json, os
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
WIDTHS = (360, 390, 430)
TG_STUB = """window.Telegram={WebApp:{initData:'mock',ready(){},expand(){},close(){},onEvent(){},setHeaderColor(){},setBackgroundColor(){},
setBottomBarColor(){},showConfirm(m,cb){cb(true)},openTelegramLink(){},HapticFeedback:{impactOccurred(){}},
colorScheme:matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light',themeParams:{},BackButton:{onClick(){},show(){},hide(){}},MainButton:{hide(){},show(){},setParams(){},onClick(){}},enableClosingConfirmation(){},disableClosingConfirmation(){},showAlert(){},openLink(){}}};"""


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
    mf = ROOT / f"tools/design/mock/{stem}.json"
    spec = json.loads(mf.read_text(encoding="utf-8")) if mf.exists() else {}
    api, views = spec.get("api", {}), spec.get("views", {"": ""})
    css = (ROOT / "app/web/theme.css").read_text(encoding="utf-8"); js = (ROOT / "app/web/theme.js").read_text(encoding="utf-8")

    def reply(route):
        key = route.request.url.split("/o/api/")[1].split("?")[0]
        if key in ("page", "ppage", "psol"):                       # test sahifasi rasmi (soxta)
            return route.fulfill(body=(ROOT / "tools/design/mock/page.svg").read_bytes(), content_type="image/svg+xml")
        route.fulfill(body=json.dumps(api.get(key, {"ok": False, "error": "mock yo'q: " + key})), content_type="application/json")

    with sync_playwright() as p:
        b = p.chromium.launch()
        for theme in ("light", "dark"):
            for season in (True, False):
                for w in WIDTHS:
                    ctx = b.new_context(viewport={"width": w, "height": 780}, device_scale_factor=2, color_scheme=theme)
                    pg = ctx.new_page(); errs = []
                    pg.on("pageerror", lambda e: errs.append(str(e)))
                    pg.route("**/o/theme.css", lambda r, q=None: r.fulfill(body=css, content_type="text/css"))
                    body_js = f"window.ELNUR_SEASON={str(season).lower()};\n" + js
                    pg.route("**/o/theme.js", lambda r, q=None, b=body_js: r.fulfill(body=b, content_type="application/javascript"))
                    pg.route("**/telegram.org/**", lambda r, q=None: r.fulfill(body=TG_STUB, content_type="application/javascript"))
                    pg.route("**/fonts.googleapis.com/**", lambda r, q=None: r.abort())
                    pg.route("**/o/api/**", lambda r, q=None: reply(r))
                    if os.environ.get("VARIANT"): pg.add_init_script("new MutationObserver(function(m,o){var r=document.documentElement;if(r){r.setAttribute('data-v','%s');}}).observe(document,{childList:true,subtree:true});document.addEventListener('DOMContentLoaded',function(){document.documentElement.setAttribute('data-v','%s')})" % (os.environ["VARIANT"], os.environ["VARIANT"]))
                    pg.goto(base + str(page_path.relative_to(ROOT)) + spec.get("query", "")); pg.wait_for_timeout(500)
                    for vname, code in views.items():
                        if (w != 390 or not season) and vname not in ("", next(iter(views))):
                            continue                      # qo'shimcha ko'rinishlar faqat 390 px + bezak bilan
                        if code:
                            pg.evaluate(code); pg.wait_for_timeout(300)
                        name = f"{stem}{'_' + vname if vname else ''}_{theme}_{'ny' if season else 'plain'}_{w}.png"
                        pg.screenshot(path=str(out / name), full_page=(w == 390))
                    if errs:
                        print("JS xato:", stem, theme, w, errs[:2])
                    ctx.close()
        b.close()
    srv.shutdown()
    print("tayyor:", out)


if __name__ == "__main__":
    main()
