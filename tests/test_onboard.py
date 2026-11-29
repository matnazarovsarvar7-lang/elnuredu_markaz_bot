"""8-bosqich: kirish eshigi — profil, rozilik, voronka, kabinet imtihonsiz, ochiq imtihonlar, o'chirish."""
from datetime import timedelta

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import online_api as API
from app.bot import online as O
from app.db.models import Base, Moc, Setting
from app.logic import moc as M
from app.logic import onboard as OB
from tests.test_goal import _cfg, _init
from tests.test_story import FakeBot


def test_clean_name():
    assert OB.clean_name("  aliyev   vali ") == "Aliyev Vali"
    assert OB.clean_name("Vali") is None
    assert OB.clean_name("Vali 7") is None
    assert OB.clean_name("A B") is None
    assert OB.clean_name("O'tkir Ahmedov") == "O'tkir Ahmedov"
    assert OB.clean_name("x" * 70 + " y") is None


SPEC = M.PRESETS["ms"][1]


@pytest.fixture
async def env(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(API, "Session", sess)
    yield sess
    await eng.dispose()


async def test_funnel_save_erase(env):
    async with env() as s:
        await OB.bump(s, "start"); await OB.bump(s, "start"); await OB.bump(s, "done"); await OB.bump(s, "zzz")
        await OB.save(s, 5, "Aliyev Vali", "+998900000000")
        s.add(Setting(key="goal:5", value={"exam": "milliy"}))
        s.add(Setting(key="prac:5:9", value={"x": 1}))
        s.add(Setting(key="prof:6", value={"name": "Boshqa Odam", "phone": "1"}))
        await s.commit()
    async with env() as s:
        f = await OB.funnel(s)
        assert f["start"] == 2 and f["done"] == 1
        assert (await OB.get(s, 5))["name"] == "Aliyev Vali"
        assert await OB.erase(s, 5) == 3
        await s.commit()
    async with env() as s:
        assert await OB.get(s, 5) is None
        assert await OB.get(s, 6) is not None            # boshqa odamniki tegilmaydi


async def test_cabinet_gate_and_open_exams(env):
    now = O.now()
    st = now + timedelta(days=3)
    async with env() as s:
        s.add_all([Moc(kind="moc", title="Ochiq MOC", spec=SPEC, date=st.date(), status="tayyor",
                       meta={**_cfg(st), "public": True}, keys={}, price=0),
                   Moc(kind="moc", title="Yopiq MOC", spec=SPEC, date=st.date(), status="tayyor",
                       meta=_cfg(st), keys={}, price=0)])
        await s.commit()
    app = web.Application()
    app["bot"] = FakeBot()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as cl:
        init = _init(42)
        r = await (await cl.post("/o/api/home", json={"init": init})).json()
        assert not r["ok"]                                           # profilsiz — yopiq
        r = await (await cl.post("/o/api/open", json={"init": init})).json()
        assert not r["ok"]
        async with env() as s:
            await OB.save(s, 42, "Aliyev Vali", "+998900000000"); await s.commit()
        r = await (await cl.post("/o/api/home", json={"init": init})).json()
        assert r["ok"] and r["name"] == "Aliyev Vali" and r["exams"] == [] and r["last"] is None and r["next"] is None
        r = await (await cl.post("/o/api/open", json={"init": init})).json()
        assert [x["title"] for x in r["items"]] == ["Ochiq MOC"]     # faqat e'lon qilingani
        r = await (await cl.post("/o/api/nur", json={"init": init})).json()
        assert r["ok"]
        r = await (await cl.post("/o/api/home", json={"init": _init(43)})).json()
        assert not r["ok"]                                           # boshqa odamga profil o'tmaydi
