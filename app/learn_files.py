"""O'quv yo'li kontentini bazaga yozish: botdan yuklangan fayl va repodagi app/content/mavzu/*.txt fayllari.

Repodagi fayl server ishga tushganda bir marta (mazmuni o'zgarsa, yana) o'zi qo'yiladi. Botdan qo'lda yuklangan qism ustidan
yozilmaydi: u content["own"] da belgilanadi. Har yozishdan oldingi holat saqlanadi, bir bosishda qaytarish mumkin."""
from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from sqlalchemy import or_, select, update

from app.db.models import LearnQuestion, LearnTest, LearnTopic, Setting
from app.db.session import Session
from app.learn_api import apply_order
from app.logic import learn as L
from app.logic import learnfile as LF

log = logging.getLogger(__name__)
DIR = Path(__file__).parent / "content" / "mavzu"
PARTS = ("goals", "video", "quiz", "videos", "lesson", "examples")


async def _get(s, key: str) -> dict:
    row = await s.get(Setting, key)
    return dict(row.value or {}) if row else {}


async def _put(s, key: str, value: dict) -> None:
    row = await s.get(Setting, key)
    if row:
        row.value = value
    else:
        s.add(Setting(key=key, value=value))


async def _active(s, code: str) -> list[LearnQuestion]:
    return list((await s.execute(select(LearnQuestion).where(LearnQuestion.topic == code, LearnQuestion.active)
                                 .order_by(LearnQuestion.id))).scalars())


async def _state(s, t: LearnTopic) -> dict:
    return {"content": dict(t.content or {}), "title": t.title, "qids": [q.id for q in await _active(s, t.code)]}


async def save(s, p: LF.Pack, pdf_ids: dict[str, str], repo: bool = False) -> dict:
    """Tekshirilgan paketni yozadi. Berilgan qism eskisini almashtiradi; eski savollar natijalar uchun saqlanib, yopiladi."""
    rows = {t.code: t for t in (await s.execute(select(LearnTopic))).scalars()}
    apply_order(s, rows, p.order)
    nq = 0
    for x in p.good:
        t = rows[x.code]
        new = {k: v for k in PARTS if (v := getattr(x, k))}
        c = dict(t.content or {})
        own = set(c.get("own") or [])
        qs = x.questions
        if repo:
            new = {k: v for k, v in new.items() if k not in own}
            qs = [] if "q" in own else qs
            for a, b in zip(new.get("videos") or [], c.get("videos") or []):
                a["v"] = a["v"] or b["v"]                          # botdan qo'yilgan havola faylda bo'sh bo'lsa ham qoladi
        if new or qs:
            await _put(s, f"learn:bak:{x.code}", await _state(s, t))
        if new.get("video"):
            c.pop("videos", None)
        c |= new
        if not repo:
            c["own"] = sorted(own | set(new) | ({"q"} if qs else set()))
        t.content = c
        t.title = x.title if x.title and not repo else t.title
        if qs:
            got = {q["part"] for q in qs}                         # faqat vazifa yoki faqat chiqish berilsa, ikkinchisi o'z joyida qoladi
            old = update(LearnQuestion).where(LearnQuestion.topic == x.code)
            if None not in got:
                old = old.where(or_(LearnQuestion.part.is_(None), LearnQuestion.part.in_(got)))
            await s.execute(old.values(active=False))
            s.add_all([LearnQuestion(topic=x.code, **q) for q in qs])
            nq += len(qs)
    nt, mine = 0, await _get(s, "learn:own")
    for x in p.tests.values():
        if x.errors:
            continue
        code = f"im:{x.ref}" if x.kind == "imtihon" else f"nz:{rows[x.ref].track}:{rows[x.ref].sec_n}"
        if repo and code in mine:
            continue
        if not repo:
            mine[code] = 1
        t = await s.get(LearnTest, code)
        if not t:
            t = LearnTest(code=code)
            s.add(t)
        t.active, nt = not x.closed, nt + 1
        if x.closed:
            continue
        t.title, t.note, t.minutes, t.count = x.title, x.note, x.minutes, x.count
        await s.execute(update(LearnQuestion).where(LearnQuestion.topic == code).values(active=False))
        s.add_all([LearnQuestion(topic=code, **{**q, "sample": False, "sub": q["sub"] or (rows[q["link"]].title if q["link"] else "")}) for q in x.questions])
        nq += len(x.questions)
    if nt and not repo:
        await _put(s, "learn:own", mine)
    for code, fid in pdf_ids.items():
        rows[code].content = {**(rows[code].content or {}), "pdf": fid}
    if p.site and not repo:
        await _put(s, "site:info", {**await _get(s, "site:info"), **p.site})
    return {"topics": len(p.good), "q": nq, "tests": nt, "pdf": len(pdf_ids)}


def set_video(c: dict, n: int, v: str) -> dict:
    """Botdan yuborilgan havola: mavzuning n-videosiga qo'yiladi."""
    vs = [dict(x) for x in c.get("videos") or []]
    if not vs and n == 1:
        return {**c, "video": v, "own": sorted({*(c.get("own") or []), "video"})}
    if not vs and c.get("video"):
        vs = [{"h": "", "v": c["video"], "quiz": c.get("quiz") or []}]
    while len(vs) < n:
        vs.append({"h": "", "v": "", "quiz": []})
    vs[n - 1]["v"] = v
    return {**c, "videos": vs}


async def remove(s, t: LearnTopic) -> None:
    """Dars matni, misol va savollarni saytdan oladi (video va PDF qoladi). Repodagi o'sha fayl qayta qo'yilmaydi, yangilangani qo'yiladi."""
    await _put(s, f"learn:bak:{t.code}", await _state(s, t))
    t.content = {k: v for k, v in (t.content or {}).items() if k in ("video", "quiz", "videos", "tgv", "pdf")}
    await s.execute(update(LearnQuestion).where(LearnQuestion.topic == t.code).values(active=False))


async def restore(s, t: LearnTopic) -> bool:
    """Oldingi holat bilan almashtiradi (qayta bosilsa, yana qaytadi). Video va PDF hozirgisi qoladi."""
    b = await _get(s, f"learn:bak:{t.code}")
    if not b:
        return False
    await _put(s, f"learn:bak:{t.code}", await _state(s, t))
    now = t.content or {}
    t.content = {k: v for k, v in b["content"].items() if k not in ("tgv", "pdf")} | {k: now[k] for k in ("tgv", "pdf") if k in now}
    await s.execute(update(LearnQuestion).where(LearnQuestion.topic == t.code).values(active=False))
    await s.execute(update(LearnQuestion).where(LearnQuestion.id.in_(b["qids"] or [-1])).values(active=True))
    return True


async def _legacy(s, t: LearnTopic, x: LF.TopicPart, seed: dict) -> None:
    """Bu tizimdan oldin botdan yuklangan kontent ham «own» deb belgilanadi (namuna yoki xuddi shu matn bo'lmasa)."""
    c, base = dict(t.content or {}), seed["content"].get(t.code, {})
    if "own" in c:
        return
    own = {k for k in PARTS if c.get(k) and c[k] not in (base.get(k), getattr(x, k))}
    known = {q["text"] for q in seed["questions"]} | {q["text"] for q in x.questions}
    if any(q.text not in known for q in await _active(s, t.code)):
        own.add("q")
    if own:
        t.content = c | {"own": sorted(own)}


async def load_repo() -> list[str]:
    """Repodagi yangi yoki o'zgargan fayllarni qo'yadi. Qaytaradi: qo'yilgan mavzu va testlar ro'yxati (rahbarga xabar uchun)."""
    done: list[str] = []
    async with Session() as s:
        was = await _get(s, "learn:files")
        now: dict = {}
        ts = {t.code: t for t in (await s.execute(select(LearnTopic).where(LearnTopic.active))).scalars()}
        old_codes = {c for v in was.values() for c in v["codes"]}
        seed = L.seed()
        for f in sorted(DIR.glob("*.txt")):
            raw = f.read_bytes()
            sha = hashlib.sha256(raw).hexdigest()[:20]
            if was.get(f.name, {}).get("sha") == sha:
                now[f.name] = was[f.name]
                continue
            p = LF.read(f.name, raw)
            p.order, p.site = {}, {}                              # tartib va markaz ma'lumoti bu yo'l bilan o'zgarmaydi
            for x in p.topics.values():
                if x.code not in ts:
                    x.errors.append("yo'lda yo'q")
            for x in p.tests.values():
                if (x.kind == "nazorat" and x.ref not in ts) or any(q["link"] and q["link"] not in ts for q in x.questions):
                    x.errors.append("yo'lda yo'q mavzu")
            bad = p.errors + [e for x in [*p.topics.values(), *p.tests.values()] for e in x.errors]
            if bad:                                               # chala fayl qo'yilmaydi, keyingi yangilanishda yana ko'riladi
                log.error("Kontent fayli qo'yilmadi %s: %s", f.name, "; ".join(bad[:5]))
                if f.name in was:
                    now[f.name] = was[f.name]
                continue
            for x in p.good:
                if x.code not in old_codes:
                    await _legacy(s, ts[x.code], x, seed)
            await save(s, p, {}, repo=True)
            now[f.name] = {"sha": sha, "codes": sorted(p.topics)}
            done += [f"{x.code} {ts[x.code].title}" for x in p.good] + [x.title or f"{x.ref} bo'lim nazorati" for x in p.tests.values()]
        for code in old_codes - {c for v in now.values() for c in v["codes"]}:      # fayl repodan olindi
            if code in ts and not (ts[code].content or {}).get("own"):
                await remove(s, ts[code])
        if now != was:
            await _put(s, "learn:files", now)
        await s.commit()
    return done
