"""Rahbar: pul harakati tahlili — qayerdan kelib qayerga ketayotgani, kun/hafta/oy/chorak/yil kesimida,
oldingi davr (va o'tgan yilning shu davri) bilan taqqoslash, eng yaxshi va eng yomon davr.

POST /o/api/boss/flow — {init, m: kun|hafta|oy|chorak|yil}. Hisob botdagi hisobot bilan bir xil
(`reports.collect`, `reports.totals`): tushum = naqd + karta + xizmat, chiqim = xarajat + oylik/avans.
"""
from __future__ import annotations

from datetime import date, timedelta

from aiohttp import web
from sqlalchemy import func, select

from app import family_api as F
from app import online_api as OA
from app import services as S
from app.staff_api import role_of

MODES = {"kun": "Kunlik", "hafta": "Haftalik", "oy": "Oylik", "chorak": "Choraklik", "yil": "Yillik"}
COUNT = {"kun": 30, "hafta": 12, "oy": 12, "chorak": 8, "yil": 3}
MONTHS = ["yan", "fev", "mar", "apr", "may", "iyn", "iyl", "avg", "sen", "okt", "noy", "dek"]


def bucket_of(mode: str, t: date) -> tuple[date, date, str]:
    """t kiradigan davr: (boshi, oxiri, yorlig'i)."""
    if mode == "kun":
        return t, t, f"{t:%d.%m}"
    if mode == "hafta":
        a = t - timedelta(days=t.weekday())
        return a, a + timedelta(days=6), f"{a:%d.%m}"
    if mode == "oy":
        a = t.replace(day=1)
        b = (a + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        return a, b, f"{MONTHS[t.month - 1]} {t:%y}"
    if mode == "chorak":
        q = (t.month - 1) // 3
        a = date(t.year, q * 3 + 1, 1)
        b = (date(t.year + (q == 3), (q + 1) * 3 % 12 + 1, 1)) - timedelta(days=1)
        return a, b, f"{q + 1}-chorak {t:%y}"
    return date(t.year, 1, 1), date(t.year, 12, 31), str(t.year)


def buckets(mode: str, t: date, n: int | None = None) -> list[tuple[date, date, str]]:
    """Oxirgi n ta davr (eskidan yangiga); oxirgisi — joriy (tugamagan bo'lishi mumkin)."""
    out, cur = [], t
    for _ in range(n or COUNT[mode]):
        a, b, lab = bucket_of(mode, cur)
        out.append((a, b, lab))
        cur = a - timedelta(days=1)
    return out[::-1]


def _slice(data: dict, a: date, b: date) -> dict:
    return {k: [r for r in v if a <= r["date"] <= b] for k, v in data.items()}


def pct(cur: int, prev: int) -> float | None:
    if not prev:
        return None
    return round(100 * (cur - prev) / abs(prev), 1)


def summarize(data: dict, mode: str, t: date) -> dict:
    from app.bot.reports import totals
    bl = buckets(mode, t)
    rows, prev_sof, prev_t = [], None, None
    for a, b, lab in bl:
        tot = totals(_slice(data, a, b))
        r = {"label": lab, "from": f"{a:%d.%m.%Y}", "to": f"{b:%d.%m.%Y}", "tushum": tot["tushum"], "chiqim": tot["chiqim"],
             "sof": tot["sof"], "naqd": tot["naqd"], "karta": tot["karta"], "xizmat": tot["xizmat"],
             "xarajat": tot["xarajat"], "oylik": tot["oylik"], "open": b >= t}
        r["d_tushum"] = pct(r["tushum"], prev_t) if prev_t is not None else None
        r["d_sof"] = pct(r["sof"], prev_sof) if prev_sof is not None else None
        prev_t, prev_sof = r["tushum"], r["sof"]
        rows.append(r)
    full = [r for r in rows if not r["open"] and (r["tushum"] or r["chiqim"])]
    best = max(full, key=lambda r: r["sof"], default=None)
    worst = min(full, key=lambda r: r["sof"], default=None)
    top_in = max(full, key=lambda r: r["tushum"], default=None)
    cur_a, cur_b, _ = bl[-1]
    cur = _slice(data, cur_a, cur_b)
    cats: dict[str, int] = {}
    for x in cur["exps"]:
        if x["real"]:
            cats[x["category"]] = cats.get(x["category"], 0) + x["amount"]
    svc: dict[str, int] = {}
    for x in cur["sales"]:
        svc[x["service"]] = svc.get(x["service"], 0) + x["amount"]
    cur_t = totals(cur)
    ret = {"rows": rows, "best": best, "worst": worst, "top_in": top_in, "cur": rows[-1],
           "prev": rows[-2] if len(rows) > 1 else None,
           "in": [{"k": "Naqd to'lovlar", "v": cur_t["naqd"]}, {"k": "Karta to'lovlar", "v": cur_t["karta"]},
                  {"k": "Xizmat sotuvi", "v": cur_t["xizmat"]}],
           "svc": sorted(({"k": k, "v": v} for k, v in svc.items()), key=lambda z: -z["v"])[:5],
           "out": sorted(({"k": k, "v": v} for k, v in cats.items()), key=lambda z: -z["v"]) +
                  ([{"k": "Oylik va avans", "v": cur_t["oylik"]}] if cur_t["oylik"] else [])}
    ret["out"].sort(key=lambda z: -z["v"])
    # o'tgan yilning shu davri (oy, chorak, yil)
    if mode in ("oy", "chorak", "yil"):
        a, b, lab = bucket_of(mode, date(cur_a.year - 1, cur_a.month, 1))
        ly = totals(_slice(data, a, b))
        ret["yoy"] = {"label": lab, "tushum": ly["tushum"], "sof": ly["sof"], "d_tushum": pct(rows[-1]["tushum"], ly["tushum"]),
                      "d_sof": pct(rows[-1]["sof"], ly["sof"])} if (ly["tushum"] or ly["chiqim"]) else None
    return ret


async def _fetch(s, mode: str, t: date) -> dict:
    from app.bot.reports import collect
    start = buckets(mode, t)[0][0]
    if mode in ("oy", "chorak", "yil"):
        start = min(start, date(t.year - 1, 1, 1)) if mode == "yil" else start - timedelta(days=370)
    return await collect(s, start, t)


async def flow(req: web.Request) -> web.Response:
    d, tg = await OA._cab_user(req)
    if not tg:
        return OA._err("Telegram orqali oching", 403)
    mode = str(d.get("m") or "oy")
    if mode not in MODES:
        return OA._err("Davr noto'g'ri", 400)
    t = F._today()
    async with OA.Session() as s:
        who = await S.who_by_tg(s, tg)
        if not who.staff or role_of(who.staff) != "rahbar":
            return OA._err("Faqat rahbar", 403)
        data = await _fetch(s, mode, t)
        extra = await _kassa_moves(s, buckets(mode, t)[-1])
        await s.commit()
    out = summarize(data, mode, t)
    out["extra"] = extra
    return web.json_response({"ok": True, "m": mode, "label": MODES[mode], **out}, headers={"Cache-Control": "no-store"})


async def _kassa_moves(s, b) -> list[dict]:
    """Rahbar kassasidan egasi olgan va fondga ajratilgan pul (xarajat emas, taqsimot)."""
    from datetime import datetime
    from app.db.models import KassaMove
    a = datetime.combine(b[0], datetime.min.time()) - timedelta(hours=5)
    z = datetime.combine(b[1] + timedelta(days=1), datetime.min.time()) - timedelta(hours=5)
    rows = (await s.execute(select(KassaMove.kind, func.coalesce(func.sum(KassaMove.amount), 0)).where(
        KassaMove.created_at >= a, KassaMove.created_at < z, KassaMove.kind.in_(("egasi", "fond"))).group_by(KassaMove.kind))).all()
    names = {"egasi": "Egasi olgan", "fond": "Fondga ajratilgan"}
    return [{"k": names[k], "v": abs(int(v))} for k, v in rows if v]


def add_routes(app: web.Application) -> None:
    app.router.add_post("/o/api/boss/flow", flow)
