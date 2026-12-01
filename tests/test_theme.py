"""Dizayn v2: /o/theme.css va /o/theme.js; bayram bezagi Setting bilan boshqariladi."""
from datetime import date

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import online_api as API
from app import theme_api as T
from app.db.models import Base, Setting


@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    import sys
    for _n, _m in list(sys.modules.items()):
        if _n.startswith("app.") and hasattr(_m, "Session"):
            monkeypatch.setattr(_m, "Session", sess)
    app = web.Application()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.sess = sess
        yield c
    await eng.dispose()


def test_season_default_window():
    assert T.season_default(date(2026, 12, 1)) and T.season_default(date(2027, 1, 14))
    assert not T.season_default(date(2027, 1, 15)) and not T.season_default(date(2026, 7, 1))


async def test_css_and_js_served(cli):
    r = await cli.get("/o/theme.css")
    assert r.status == 200 and "text/css" in r.content_type
    t = await r.text()
    assert "--e-tap:48px" in t and 'data-theme="dark"' in t and ".e-season" in t
    j = await cli.get("/o/theme.js")
    assert j.status == 200 and (await j.text()).startswith("window.ELNUR_SEASON=")


async def test_season_switch_via_setting(cli, monkeypatch):
    monkeypatch.setattr(T, "date", type("D", (), {"today": staticmethod(lambda: date(2026, 7, 1))}))
    assert (await (await cli.get("/o/theme.js")).text()).startswith("window.ELNUR_SEASON=false")
    async with cli.sess() as s:
        s.add(Setting(key="season", value={"on": True})); await s.commit()
    assert (await (await cli.get("/o/theme.js")).text()).startswith("window.ELNUR_SEASON=true")
    async with cli.sess() as s:
        row = await s.get(Setting, "season"); row.value = {"on": False}; await s.commit()
    monkeypatch.setattr(T, "date", type("D", (), {"today": staticmethod(lambda: date(2026, 12, 20))}))
    assert (await (await cli.get("/o/theme.js")).text()).startswith("window.ELNUR_SEASON=false")
