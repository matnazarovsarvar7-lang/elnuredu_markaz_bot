"""Ochiq veb-sayt sahifalari bot serveridan ochiladi, boshqa manzillar buzilmaydi."""
import re

from aiohttp.test_utils import TestClient, TestServer

from app import site_api
from app.agent_api import make_app


async def test_site_opens_and_assets_load():
    async with TestClient(TestServer(make_app(None))) as c:
        r = await c.get("/")
        html = await r.text()
        assert r.status == 200 and r.content_type == "text/html" and "ELNUR EDU" in html
        assert "noindex" in r.headers["X-Robots-Tag"]
        local = [x for x in re.findall(r'(?:src|href)="([^"]+)"', html) if not x.startswith("http")]
        assert local
        for x in local:                                     # sahifa chaqirgan har fayl ro'yxatda bo'lsin
            a = await c.get("/" + x)
            assert a.status == 200 and len(await a.text()) > 500, x
        assert (await c.get("/agent/ping")).status == 200
        assert (await c.get("/o/theme.css")).status == 200
        for bad in ("/config.py", "/../config.py", "/site/index.html", "/.env"):
            assert (await c.get(bad)).status == 404


def test_site_files_exist():
    assert all((site_api.DIR / n).is_file() for n, _ in site_api.FILES.values())
