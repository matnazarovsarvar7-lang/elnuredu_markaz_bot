"""Natijani ota-onaga yuborish: egalik, maxfiylik, muddat, bekor qilish."""
from datetime import datetime, timedelta

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from app import parent_api as P
from app.config import settings
from app.db.models import Setting
from tests.test_goal import _init
from tests.test_nur import env, RES  # noqa: F401  (fixture)
from tests.test_story import FakeBot


@pytest.fixture
async def cli(env, monkeypatch):
    sess, ids, now = env
    monkeypatch.setattr(settings, "print_host", "x.example", raising=False)
    from app import online_api as API
    app = web.Application()
    app["bot"] = FakeBot()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.sess, c.ids = sess, ids
        yield c


async def _z(sess, tg=901):
    from sqlalchemy import select
    from app.db.models import MocSeat
    async with sess() as s:
        return (await s.execute(select(MocSeat).where(MocSeat.tg_id == tg))).scalars().first().id


async def test_create_view_revoke(cli):
    z = await _z(cli.sess)
    r = await (await cli.post("/o/api/pshare/new", json={"init": _init(901), "z": z})).json()
    assert r["ok"] and r["url"].startswith("https://x.example/o/p/")
    v = await (await cli.get("/o/api/pview?i=" + r["i"])).json()          # Telegram shart emas
    assert v["ok"] and v["total"] == 50.0 and v["name"] == "Taklif Qiluvchi"
    for bad in ("rank", "n", "phone", "tg", "tg_id"):
        assert bad not in v                                                # o'rin, son, telefon yo'q
    l = await (await cli.post("/o/api/pshare/list", json={"init": _init(901)})).json()
    assert len(l["items"]) == 1
    # boshqa odam bekor qila olmaydi
    r2 = await (await cli.post("/o/api/pshare/revoke", json={"init": _init(777), "i": r["i"]})).json()
    assert not r2["ok"]
    assert (await (await cli.get("/o/api/pview?i=" + r["i"])).json())["ok"]
    r3 = await (await cli.post("/o/api/pshare/revoke", json={"init": _init(901), "i": r["i"]})).json()
    assert r3["ok"]
    assert not (await (await cli.get("/o/api/pview?i=" + r["i"])).json())["ok"]


async def test_hide_name_owner_attest_and_garbage(cli):
    z = await _z(cli.sess)
    r = await (await cli.post("/o/api/pshare/new", json={"init": _init(901), "z": z, "hn": True})).json()
    assert (await (await cli.get("/o/api/pview?i=" + r["i"])).json())["name"] == ""
    # boshqa odamning natijasi
    r = await (await cli.post("/o/api/pshare/new", json={"init": _init(555), "z": z})).json()
    assert not r["ok"]
    # topilmaydigan / noto'g'ri id
    for i in ("zzz", "0" * 32, ""):
        assert not (await (await cli.get("/o/api/pview?i=" + i)).json())["ok"]
    # Telegramsiz
    assert not (await (await cli.post("/o/api/pshare/new", json={"z": z})).json())["ok"]


async def test_expiry_and_limit(cli):
    z = await _z(cli.sess)
    ids = []
    for _ in range(P.MAX_ACTIVE):
        r = await (await cli.post("/o/api/pshare/new", json={"init": _init(901), "z": z})).json()
        assert r["ok"]; ids.append(r["i"])
    r = await (await cli.post("/o/api/pshare/new", json={"init": _init(901), "z": z})).json()
    assert not r["ok"]                                                     # chegara
    async with cli.sess() as s:                                            # muddati o'tdi
        row = await s.get(Setting, P._lk(ids[0]))
        row.value = {**row.value, "exp": (datetime.now() - timedelta(minutes=1)).isoformat(timespec="seconds")}
        await s.commit()
    assert not (await (await cli.get("/o/api/pview?i=" + ids[0])).json())["ok"]
    r = await (await cli.post("/o/api/pshare/new", json={"init": _init(901), "z": z})).json()
    assert r["ok"]                                                         # joy bo'shadi


async def test_page_headers(cli):
    r = await cli.get("/o/p/" + "a" * 32)
    assert r.status == 200 and r.headers["Cache-Control"] == "no-store" and "noindex" in r.headers["X-Robots-Tag"]
