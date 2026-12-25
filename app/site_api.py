"""Ochiq veb-sayt: https://<PRINT_HOST>/ — app/web/site ichidagi sahifalar.

Hozir ko'rsatuv ko'rinishi (ma'lumotlar data.js da namuna, bazaga ulanmagan), shuning uchun qidiruv tizimlariga yopiq.
Faqat ro'yxatdagi fayllar beriladi."""
from pathlib import Path

from aiohttp import web

DIR = Path(__file__).parent / "web" / "site"
FILES = {"/": ("index.html", "text/html"), "/site.css": ("site.css", "text/css"),
         "/data.js": ("data.js", "application/javascript"), "/map.js": ("map.js", "application/javascript"),
         "/site.js": ("site.js", "application/javascript")}
HEAD = {"Cache-Control": "no-cache", "X-Robots-Tag": "noindex, nofollow", "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY", "Referrer-Policy": "strict-origin-when-cross-origin"}


async def page(req: web.Request) -> web.Response:
    name, kind = FILES[req.path]
    return web.Response(text=(DIR / name).read_text(encoding="utf-8"), content_type=kind, headers=HEAD)


async def robots(req: web.Request) -> web.Response:
    return web.Response(text="User-agent: *\nDisallow: /\n", content_type="text/plain")


def add_routes(app: web.Application) -> None:
    for path in FILES:
        app.router.add_get(path, page)
    app.router.add_get("/robots.txt", robots)
