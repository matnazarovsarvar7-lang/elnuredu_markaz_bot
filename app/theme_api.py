"""ELNUR EDU Design v2: umumiy /o/theme.css va /o/theme.js (barcha Mini App sahifalari ulaydi).

Bayram bezagi: Setting `season` = {"on": true|false} bilan boshqariladi; yo'q bo'lsa — 1-dekabr…14-yanvar oralig'ida
o'zi yoqiladi. Faqat ko'rinish: biznes mantiqqa tegmaydi."""
from datetime import date
from pathlib import Path

from aiohttp import web

from app.db.session import Session

CSS = Path(__file__).parent / "web" / "theme.css"
JS = Path(__file__).parent / "web" / "theme.js"


def season_default(d: date) -> bool:
    return (d.month == 12) or (d.month == 1 and d.day <= 14)


async def season_on(today: date | None = None) -> bool:
    from app.db.models import Setting
    try:
        async with Session() as s:
            row = await s.get(Setting, "season")
        v = (row.value or {}) if row else {}
        if "on" in v:
            return bool(v["on"])
    except Exception:
        pass
    return season_default(today or date.today())


async def css(req: web.Request) -> web.Response:
    return web.Response(text=CSS.read_text(encoding="utf-8"), content_type="text/css",
                        headers={"Cache-Control": "public, max-age=600"})


async def js(req: web.Request) -> web.Response:
    on = "true" if await season_on() else "false"
    return web.Response(text=f"window.ELNUR_SEASON={on};\n" + JS.read_text(encoding="utf-8"),
                        content_type="application/javascript", headers={"Cache-Control": "public, max-age=300"})


def add_routes(app: web.Application) -> None:
    app.router.add_get("/o/theme.css", css)
    app.router.add_get("/o/theme.js", js)
