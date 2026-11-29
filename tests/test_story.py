"""Kabinet 6-bosqich: story rasmi va ulashish API."""
import io
import time
from datetime import timedelta

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import online_api as API
from app.bot import cabinet as CAB
from app.bot import online as O
from app.config import settings
from app.db.models import Base, Moc, MocSeat
from app.logic import attest as A
from app.logic import moc as M
from app.logic import story as ST
from tests.test_goal import _cfg, _init

SPEC = M.PRESETS["ms"][1]
D = {"name": "Madina Yusupova", "title": "Online MOC", "date": "29.11.2026", "level": "B+", "total": 62.4,
     "path": {"names": ["C", "C+", "B", "B+", "A", "A+"], "fill": [1, 1, 1, .8, 0, 0], "goal": "A"},
     "growth": ST.growth([41.7, 47.8, 58.5, 62.4]), "bot": "x_bot", "url": "https://t.me/x_bot"}


def test_token_binds_every_parameter_and_expires():
    sg = ST.sign(5, 9, "result", 0, 0, now=1000)
    assert ST.verify(5, 9, "result", 0, 0, sg["e"], sg["t"], now=1100)
    assert not ST.verify(6, 9, "result", 0, 0, sg["e"], sg["t"], now=1100)        # boshqa odam
    assert not ST.verify(5, 10, "result", 0, 0, sg["e"], sg["t"], now=1100)       # boshqa natija
    assert not ST.verify(5, 9, "growth", 0, 0, sg["e"], sg["t"], now=1100)
    assert not ST.verify(5, 9, "result", 1, 0, sg["e"], sg["t"], now=1100)        # yashirish belgisini o'zgartirib bo'lmaydi
    assert not ST.verify(5, 9, "result", 0, 0, sg["e"], sg["t"], now=sg["e"] + 1)  # muddati o'tgan
    assert not ST.verify(5, 9, "zzz", 0, 0, sg["e"], sg["t"], now=1100)
    assert not ST.verify(5, 9, "result", 0, 0, "x", "y")


def test_growth_needs_two_and_computes_delta():
    assert ST.growth([50]) is None
    g = ST.growth([40, 45.5, 50, 52, 55, 60, 70])
    assert len(g["series"]) == 6 and g["delta"] == round(70 - 45.5, 1)


@pytest.mark.parametrize("kind", ["result", "growth"])
@pytest.mark.parametrize("hide", [False, True])
def test_render_png_size(kind, hide):
    png = ST.render(kind, {**D, "total": None if hide else 62.4, "name": "Qatnashchi" if hide else D["name"]})
    im = Image.open(io.BytesIO(png))
    assert im.size == (1080, 1920) and im.format == "PNG"


# ---------------- API ----------------
class FakeBot:
    def __init__(self):
        self.sent = []
        self.fail = False

    async def get_me(self):
        return type("U", (), {"username": "elnur_test_bot"})()

    async def send_photo(self, tg, photo, caption=""):
        if self.fail:
            raise RuntimeError("blocked")
        self.sent.append((tg, caption))


@pytest.fixture
async def cli(monkeypatch):
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(API, "Session", sess)
    monkeypatch.setattr(settings, "print_host", "cab.example.uz")
    CAB._UNAME.clear()
    now = O.now()
    res = {"total": 47.8, "total_max": 75, "level": "C", "rank": 5, "sections": []}
    async with sess() as s:
        a = Moc(kind="moc", title="MOC №1", spec=SPEC, date=(now - timedelta(days=20)).date(), status="yakun",
                meta=_cfg(now - timedelta(days=20, hours=3)), keys={}, price=0)
        b = Moc(kind="moc", title="MOC №2", spec=SPEC, date=(now - timedelta(days=5)).date(), status="yakun",
                meta=_cfg(now - timedelta(days=5, hours=3)), keys={}, price=0)
        at = Moc(kind="moc", title="Attestatsiya", spec=SPEC, date=(now - timedelta(days=2)).date(), status="yakun",
                 meta={**_cfg(now - timedelta(days=2, hours=3)), "attest": True}, keys={}, price=0)
        s.add_all([a, b, at])
        await s.flush()
        s.add_all([MocSeat(moc_id=a.id, name="Madina", tg_id=801, code="a", token="t", result={**res, "total": 41.7}),
                   MocSeat(moc_id=b.id, name="Madina", tg_id=801, code="b", token="t", result=res),
                   MocSeat(moc_id=at.id, name="Madina", tg_id=801, code="c", token="t", result=res, online={"toifa": "birinchi"}),
                   MocSeat(moc_id=b.id, name="Boshqa", tg_id=802, code="d", token="t", result=res)])
        await s.commit()
        ids = {"a": 1, "b": 2, "at": 3, "other": 4}
    app = web.Application()
    app["bot"] = FakeBot()
    API.add_routes(app)
    async with TestClient(TestServer(app)) as c:
        c.sess, c.ids, c.bot = sess, ids, app["bot"]
        yield c
    await eng.dispose()


async def _p(c, path, uid=801, **kw):
    r = await c.post(path, json={"init": _init(uid), **kw})
    return r.status, await r.json()


def _path(url):
    return url.split("cab.example.uz", 1)[1]


async def test_link_then_image(cli):
    st, d = await _p(cli, "/o/api/story/link", z=cli.ids["b"], v="result")
    assert st == 200 and d["growth"] and d["url"].startswith("https://cab.example.uz/o/story.png?")
    r = await cli.get(_path(d["url"]))
    assert r.status == 200 and r.content_type == "image/png"
    im = Image.open(io.BytesIO(await r.read()))
    assert im.size == (1080, 1920)


async def test_image_rejects_tampered_flags_and_other_user(cli):
    _, d = await _p(cli, "/o/api/story/link", z=cli.ids["b"], v="result", hs=False)
    p = _path(d["url"])
    r = await cli.get(p.replace("hs=0", "hs=1"))
    assert r.status == 403
    r = await cli.get(p.replace("u=801", "u=802"))
    assert r.status == 403
    r = await cli.get(p.replace("z=2", "z=4"))
    assert r.status == 403


async def test_other_users_result_closed(cli):
    st, d = await _p(cli, "/o/api/story/link", z=cli.ids["other"], v="result")
    assert st == 403 and not d["ok"]
    st, _ = await _p(cli, "/o/api/story/link", z=cli.ids["b"], uid=999)
    assert st == 403
    r = await cli.post("/o/api/story/link", json={"init": "hash=0&auth_date=1", "z": 2})
    assert r.status == 403


async def test_attest_not_shareable(cli):
    st, d = await _p(cli, "/o/api/story/link", z=cli.ids["at"], v="result")
    assert st == 403
    st, _ = await _p(cli, "/o/api/story/send", z=cli.ids["at"], v="result")
    assert st == 403


async def test_growth_needs_second_result(cli):
    async with cli.sess() as s:
        z = await s.get(MocSeat, cli.ids["a"])
        z.result = None
        await s.commit()
    st, d = await _p(cli, "/o/api/story/link", z=cli.ids["b"], v="result")
    assert st == 200 and d["growth"] is False                      # attestatsiya natijasi o'sishga kirmaydi
    st, d = await _p(cli, "/o/api/story/link", z=cli.ids["b"], v="growth")
    assert st == 409


async def test_no_print_host_gives_empty_url(cli, monkeypatch):
    monkeypatch.setattr(settings, "print_host", "")
    st, d = await _p(cli, "/o/api/story/link", z=cli.ids["b"], v="result")
    assert st == 200 and d["url"] == ""


async def test_send_to_chat_and_blocked_bot(cli):
    st, d = await _p(cli, "/o/api/story/send", z=cli.ids["b"], v="growth", hs=True, hn=True)
    assert st == 200 and d["ok"] and cli.bot.sent[0][0] == 801
    cli.bot.fail = True
    st, d = await _p(cli, "/o/api/story/send", z=cli.ids["b"], v="result")
    assert st == 409 and "/start" in d["error"]


async def test_result_page_flags_share_only_for_owner(cli):
    st, d = await _p(cli, "/o/api/result", z=cli.ids["b"])
    assert d["share"] is True
    st, d = await _p(cli, "/o/api/result", z=cli.ids["at"])
    assert d["share"] is False
    st, d = await _p(cli, "/o/api/home")
    assert any(h["att"] for h in d["history"]) and any(not h["att"] for h in d["history"])
