"""O'quv yo'li API'si (/s/api/...): mavzular, mashq va testlar, natijalar, haftalik tahlil.

Hamma so'rov POST + JSON. Kirgan odam sayt sessiyasidan aniqlanadi (app/web_auth.py). To'g'ri javob faqat javob
berilgandan keyin (mashq) yoki test topshirilgandan keyin (yechim bilan) yuboriladi. Har kim faqat o'zinikini ko'radi.
"""
from __future__ import annotations

import re
import secrets
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

from aiohttp import web
from sqlalchemy import func, select, update

from app import web_auth as WA
from app.db.models import (Certificate, LearnNote, LearnProgress, LearnQuestion, LearnRun, LearnTest, LearnTopic, Moc, MocSeat, Setting, Staff,
                           Student)
from app.db.session import Session
from app.logic import goal as G
from app.logic import learn as L
from app.logic import terms as T
from app.logic import way as W

KINDS = {"mashq", "test", "nazorat", "daraja", "variant", "imtihon", "takror", "namuna"}
GUEST = {"namuna", "daraja"}
LIVE = {"namuna"}                                              # javob darrov ochiladi; qolganida topshirilgach
TITLES = {"mashq": "Uyga vazifa", "test": "O'zlashtirish testi", "nazorat": "Bo'lim nazorati", "daraja": "Darajamni aniqlash",
          "variant": "Aralash variant", "imtihon": "Sinov imtihoni", "takror": "Takrorlash", "namuna": "Namuna savollar"}


PLAN = {"m1": 4, "m2": 4, "gm": 6, "fz": 3, "bi": 3}      # content/mavzular.txt da yo'l o'zgarsa, o'sha yo'lniki oshiriladi


def apply_order(s, rows: dict[str, LearnTopic], order: dict) -> None:
    """Mavzular tartibi: kod doimiy (dars, savol, natija unga bog'langan), nomi va o'rni o'zgaradi. Ro'yxatda yo'g'i yashirinadi."""
    for track, secs in order.items():
        base = list(L.TRACKS).index(track) * 1000
        # bo'lim raqami — doimiy belgi (nazorat natijasi shunga bog'langan): nomi o'zgarmasa, raqami ham o'zgarmaydi
        nums = {t.sec: t.sec_n for t in rows.values() if t.track == track}
        top = max(nums.values(), default=0)
        for t in rows.values():
            if t.track == track:
                t.active = False
        i = 0
        for sec, l in secs:
            if sec not in nums:
                top += 1
                nums[sec] = top
            for code, name in l:
                t = rows.get(code)
                if not t:
                    t = rows[code] = LearnTopic(code=code, track=track, title=name, content={}, sec=sec, sec_n=0, pos=0)
                    s.add(t)
                t.sec, t.sec_n, t.pos, t.active, t.title = sec, nums[sec], base + i, True, name or t.title
                i += 1


async def ensure_seed() -> None:
    """Ishga tushganda: mavzular ro'yxati (content/mavzular.txt) har versiyada bir marta qo'yiladi, namuna dars va savollar o'z mavzusiga
    joylanadi. Fayldan chiqqan mavzu yashirinadi, uning darsi va natijalari bazada qoladi. Rahbar keyin /kontent orqali o'zgartira oladi."""
    from app.logic import learnfile as LF
    async with Session() as s:
        row = await s.get(Setting, "learn:plan")
        was = dict(row.value or {}) if row else {}
        todo = [k for k, v in PLAN.items() if was.get(k, was.get("v", 0)) < v]
        if not todo:
            return
        rows = {t.code: t for t in (await s.execute(select(LearnTopic))).scalars()}
        fresh = not rows
        p = LF.parse_text((Path(__file__).parent / "content" / "mavzular.txt").read_text("utf-8"))
        apply_order(s, rows, {k: p.order.get(k, []) for k in todo})
        d = L.seed()
        for code, c in d["content"].items():
            if code[:2] in todo and code in rows and not rows[code].content:
                rows[code].content = c
        for q in d["questions"]:
            if fresh:
                s.add(LearnQuestion(**q))
            elif q["topic"][:2] in todo:                      # namuna savol oldingi ro'yxatdagi mavzuda turgan bo'lsa, ko'chadi
                await s.execute(update(LearnQuestion).where(LearnQuestion.text == q["text"], LearnQuestion.solution == q["solution"])
                                .values(topic=q["topic"], sub=q["sub"], sample=bool(q.get("sample"))))
        if row:
            row.value = dict(PLAN)
        else:
            s.add(Setting(key="learn:plan", value=dict(PLAN)))
        await s.commit()


async def _topics(s) -> list[LearnTopic]:
    return list((await s.execute(select(LearnTopic).where(LearnTopic.active).order_by(LearnTopic.pos))).scalars())


def _lesson(t: LearnTopic) -> list:
    """Dars ekranlari. Matn yo'q, lekin video yoki PDF bor bo'lsa — bitta ekran."""
    c = t.content or {}
    return c.get("lesson") or ([{"h": t.title, "p": ""}] if _videos(t) or c.get("tgv") or c.get("pdf") else [])


def _videos(t: LearnTopic) -> list[dict]:
    """Mavzu videolari: [{h, v, quiz}]. Havolasi yo'q video va vaqti qo'yilmagan savol hali ko'rsatilmaydi."""
    c = t.content or {}
    vs = c.get("videos") or [{"h": "", "v": c.get("video") or "", "quiz": c.get("quiz") or []}]
    return [{**x, "quiz": [q for q in x["quiz"] if q["t"] is not None]} for x in vs if x["v"]]


async def _bank(s, codes: list[str]) -> list[LearnQuestion]:
    return list((await s.execute(select(LearnQuestion).where(LearnQuestion.topic.in_(codes), LearnQuestion.active)
                                 .order_by(LearnQuestion.id))).scalars())


async def _prog(s, tg: int, code: str) -> LearnProgress:
    p = (await s.execute(select(LearnProgress).where(LearnProgress.tg_id == tg, LearnProgress.topic == code))).scalar_one_or_none()
    if not p:
        p = LearnProgress(tg_id=tg, topic=code, lesson=0, examples=0, practice=0, best=0, opened=False)
        s.add(p)
    return p


async def _name(s, tg: int, fallback: str) -> str:
    from app.logic import onboard as OB
    prof = await OB.get(s, tg)
    if prof:
        return prof["name"]
    for M in (Student, Staff):
        n = (await s.execute(select(M.full_name).where(M.tg_id == tg).limit(1))).scalar()
        if n:
            return n
    return fallback or "O'quvchi"


async def _pref(s, tg: int) -> dict:
    row = await s.get(Setting, f"lrn:{tg}")
    return dict(row.value or {}) if row else {}


def _iso(d: datetime) -> str:
    return f"{d:%d.%m}"


async def _ways(s, tracks: dict) -> list[dict]:
    """Kirish yo'lida chiqadigan fanlar va maqsadlar (app/logic/way.py)."""
    from app.bot import online as O
    act, over = await s.get(Setting, "subjects_active"), await s.get(Setting, "way_why")
    exams, attest, now = set(), set(), O.now()
    for m in (await s.execute(select(Moc).where(Moc.status == "tayyor").order_by(Moc.date.desc()).limit(40))).scalars():
        if O.is_online(m) and (m.meta or {}).get("public") and now < O.times(m)[1] and (f := G.subject_of(m.title, m.meta)):
            (attest if (m.meta or {}).get("attest") else exams).add(f)
    return W.offers(tracks, G.active_subjects(act.value) if act else None, exams, attest, over.value if over else None)


async def _tracks(s) -> tuple[list, dict, dict, dict]:
    """(mavzular, yo'llar tuzilmasi, mavzudagi savollar soni, tayyor testlar)."""
    ts = await _topics(s)
    parts: dict = {}
    for c, part, n in (await s.execute(select(LearnQuestion.topic, LearnQuestion.part, func.count(LearnQuestion.id))
                                       .where(LearnQuestion.active).group_by(LearnQuestion.topic, LearnQuestion.part))).all():
        parts.setdefault(c, {})[part] = n
    cnt = {c: sum(x.values()) for c, x in parts.items()}
    tracks: dict = {}
    for t in ts:
        if t.track not in L.TRACKS:
            continue
        tr = tracks.setdefault(t.track, {"sec": []})
        if not tr["sec"] or tr["sec"][-1]["n"] != t.sec_n:
            tr["sec"].append({"n": t.sec_n, "name": t.sec, "topics": [], "q": 0})
        c = t.content or {}
        px = parts.get(t.code, {})
        nv, nx = L.sizes(px.get(None, 0), px.get("vazifa", 0), px.get("chiqish", 0))
        tr["sec"][-1]["topics"].append({"v": nv, "x": nx, "c": t.code, "t": t.title, "lesson": len(_lesson(t)),
                                        "q": cnt.get(t.code, 0)})
        tr["sec"][-1]["q"] += cnt.get(t.code, 0)
    tracks = {k: tracks.get(k, {"sec": []}) for k in L.TRACKS}         # rejasi yo'q yo'l ham ko'rinadi: «Tez orada»
    own = {}
    for t in (await s.execute(select(LearnTest).where(LearnTest.active))).scalars():
        if cnt.get(t.code):
            n = min(t.count or 999, cnt[t.code])
            own[t.code] = {"n": n, "min": t.minutes or (L.minutes(n) if t.code[:2] == "im" else None), "t": t.title, "note": t.note}
    for k, tr in tracks.items():
        back = 0
        for x in tr["sec"]:
            nb = min(L.N_BACK, back)
            x["nz"] = min(L.N_SECTION - nb, x["q"]) + nb if x["q"] >= L.MIN_SECTION and len(x["topics"]) > 1 else 0    # bitta mavzuli bo'limga o'zlashtirish testi yetadi
            back += x["q"]
            x["own"] = own.get(f"nz:{k}:{x['n']}")
        tr["exams"] = [{"no": no, **own[f"im:{k}:{no}"]} for no in sorted(int(c.split(":")[2]) for c in own if c.startswith(f"im:{k}:"))]
        tr["name"], tr["sub"] = L.TRACKS[k]
        tr["level"] = sum(1 for x in tr["sec"] for t in x["topics"] if t["q"]) >= L.MIN_LEVEL
    return ts, tracks, cnt, own


async def me(req: web.Request, d: dict, ses) -> dict:
    """Sahifa ochilganda kerak bo'ladigan hamma narsa: tuzilma + (kirgan bo'lsa) o'z natijalari."""
    async with Session() as s:
        ts, tracks, cnt, own = await _tracks(s)
        sample = (await s.execute(select(func.count(LearnQuestion.id)).where(LearnQuestion.sample, LearnQuestion.active))).scalar()
        out = {"ok": True, "user": None, "tracks": tracks, "sample": bool(sample), "ways": await _ways(s, tracks)}
        if not ses:
            return out
        tg = ses.tg_id
        pref = await _pref(s, tg)
        name = await _name(s, tg, ses.name)
        out["user"] = {"name": name, "ini": "".join(w[0] for w in name.split()[:2]).upper(), "terms": bool(await T.get(s, tg))}
        ps = (await s.execute(select(LearnProgress).where(LearnProgress.tg_id == tg))).scalars().all()
        out["prog"] = {p.topic: L.shares(p) for p in ps}
        out["opened"] = [p.topic for p in ps if p.opened]
        way = W.clean(pref.get("way") or {}, out["ways"])           # fan yoki yo'l keyin yopilgan bo'lsa, qaytadan so'raladi
        if not way and not pref.get("way"):
            seen = max((p for p in ps if p.lesson or p.best or p.practice), key=lambda p: p.id, default=None)
            way = W.derive(seen.topic[:2] if seen else None, pref.get("goal", ""), out["ways"])
        wish = await s.get(Setting, f"wish:{tg}")
        out["user"] |= {"way": way, "wish": (wish.value or {}).get("list", []) if wish else []}
        out["nofan"] = [f for f in G.ALL_SUBJECTS if f not in {x["f"] for x in out["ways"]}]
        runs = (await s.execute(select(LearnRun).where(LearnRun.tg_id == tg).order_by(LearnRun.id.desc()).limit(300))).scalars().all()
        for r in runs:                                           # vaqti tugab, sahifa yopilib qolgan test ham hisoblanadi
            if r.ends_at and not r.finished_at and datetime.now() > r.ends_at + timedelta(seconds=30):
                _close(r, await _run_qs(s, r), r.ends_at)
        due = await _due(s, tg, {c for c in cnt if cnt[c]} & {t.code for t in ts})
        await s.commit()
        soon = min((p.rev_due for p in ps if p.rev_due), default=None)
        out["review"] = {"topics": len(due), "n": sum(min(L.REVIEW_EACH, cnt[p.topic]) for p in due[:L.REVIEW_TOPICS]),
                         "list": [next(t.title for t in ts if t.code == p.topic) for p in due[:L.REVIEW_TOPICS]], "next": _iso(soon) if soon and not due else ""}
        out["secs"], out["exams"] = {}, {}
        for r in runs:
            if r.kind in ("nazorat", "imtihon") and r.finished_at:
                best = out["secs" if r.kind == "nazorat" else "exams"]
                best[r.ref] = max(best.get(r.ref, 0), L.percent(r.correct or 0, len(r.qids)))
        titles = {t.code: t.title for t in ts} | {c: x["t"] for c, x in own.items()}
        out["hist"] = [{"id": r.token, "t": _ref_title(r, titles, tracks), "k": TITLES[r.kind], "d": _iso(r.finished_at),
                        "p": L.percent(r.correct or 0, len(r.qids))} for r in runs if r.finished_at][:40]
        out["week"] = await _week(s, ps, runs, titles)
        out["certs"] = await _certs(s, tg)
        return out


async def _due(s, tg: int, codes: set) -> list[LearnProgress]:
    """Bugun takrorlanadigan mavzular. Test o'tilgan kundan L.REVIEW bo'yicha navbatga tushadi."""
    today = date.today()
    ps = (await s.execute(select(LearnProgress).where(LearnProgress.tg_id == tg, LearnProgress.passed_at.is_not(None)))).scalars().all()
    for p in ps:
        if p.rev_stage is None:                                  # yangi o'tilgan yoki shu tizimdan oldin o'tilgan mavzu
            p.rev_stage, p.rev_due = 0, p.passed_at.date() + timedelta(days=L.REVIEW[0])
    return sorted((p for p in ps if p.rev_due and p.rev_due <= today and p.topic in codes), key=lambda p: (p.rev_due, p.id))


def _ref_title(r: LearnRun, titles: dict, tracks: dict) -> str:
    if r.kind == "imtihon":
        return titles.get(f"im:{r.ref}") or TITLES[r.kind]
    if r.ref in titles:
        return titles[r.ref]
    k, _, n = r.ref.partition(":")
    if n and k in tracks:
        nm = next((x["name"] for x in tracks[k]["sec"] if str(x["n"]) == n), "")
        return f"{n}. {nm}" if nm else TITLES[r.kind]
    return L.TRACKS[k][0] if k in L.TRACKS else TITLES[r.kind]


async def _week(s, ps, runs, titles) -> dict:
    now = datetime.now()
    mon = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    mine = [r for r in runs if r.created_at >= mon]
    ids = {q for r in mine for q in r.qids}
    qs = {q.id: q for q in (await s.execute(select(LearnQuestion).where(LearnQuestion.id.in_(ids or {-1})))).scalars()}
    days, ok, bad = [0] * 7, Counter(), Counter()
    for r in mine:
        for qid, pm, a in zip(r.qids, r.perms, r.ans):
            q = qs.get(qid)
            if a is None or not q or (r.kind not in LIVE and not r.finished_at):       # test tugamaguncha natija sezilmasin
                continue
            days[r.created_at.weekday()] += 1
            (ok if pm[a] == q.answer else bad)[(q.link or q.topic, q.sub or titles.get(q.link or q.topic, ""))] += 1
    n, good = sum(days), sum(ok.values())
    tot = {k: ok[k] + bad[k] for k in {*ok, *bad}}
    big = [k for k, v in tot.items() if v >= 3]
    row = lambda k: {"c": k[0], "t": k[1], "ok": ok[k], "n": tot[k]}                    # noqa: E731
    strong = max(big, key=lambda k: (ok[k] / tot[k], tot[k]), default=None)
    weak = min(big, key=lambda k: ok[k] / tot[k], default=None)
    return {"days": days, "today": now.weekday(), "n": n, "pct": L.percent(good, n),
            "topics": sum(1 for p in ps if p.passed_at and p.passed_at >= mon),
            "strong": row(strong) if strong and ok[strong] / tot[strong] >= .7 else None,
            "weak": row(weak) if weak and ok[weak] / tot[weak] < .7 else None}


async def _certs(s, tg: int) -> list:
    sids = select(Student.id).where(Student.tg_id == tg)
    zids = select(MocSeat.id).where(MocSeat.tg_id == tg)
    rows = (await s.execute(select(Certificate).where(Certificate.student_id.in_(sids) | Certificate.seat_id.in_(zids))
                            .order_by(Certificate.id.desc()).limit(30))).scalars()
    return [{"code": f"{c.id}_{c.token}", **cert_view(c)} for c in rows]


def cert_view(c: Certificate) -> dict:
    from app.logic.certificate import uz
    d = c.data or {}
    big = f"{d['score_big']} {uz(d.get('score_small', ''))}".strip() if d.get("score_big") else ""
    return {"no": f"ELN-{c.created_at.year}-{c.id:05d}", "name": c.name, "kind": uz(d.get("category", "")), "score": big,
            "place": c.place, "date": d.get("date", ""), "moc": c.kind.startswith("moc")}


async def topic(req, d, ses) -> dict:
    async with Session() as s:
        t = (await s.execute(select(LearnTopic).where(LearnTopic.code == str(d.get("code", ""))[:20], LearnTopic.active))).scalar_one_or_none()
        if not t:
            return {"error": "Mavzu topilmadi"}
        c = t.content or {}
        out = {"ok": True, "goals": c.get("goals") or [], "lesson": _lesson(t),
               "videos": [{"h": x["h"], "v": x["v"], "quiz": [{k: q[k] for k in ("t", "q", "o")} for q in x["quiz"]]} for x in _videos(t)], "pdf": f"/s/pdf/{t.code}" if c.get("pdf") else "", "tgv": ""}
        if c.get("tgv") and not out["videos"]:
            from app.bot.cabinet import _uname
            u = await _uname(req.app["bot"])
            out["tgv"] = f"https://t.me/{u}?start=v{t.code}" if u else ""
        if ses:                                              # mashqdagi xatolar: oxirgi mashq bo'yicha
            r = (await s.execute(select(LearnRun).where(LearnRun.tg_id == ses.tg_id, LearnRun.kind == "mashq", LearnRun.ref == t.code)
                                 .order_by(LearnRun.id.desc()).limit(1))).scalar_one_or_none()
            if r:
                qs = await _run_qs(s, r)
                bad = [i for i, q in enumerate(qs) if r.ans[i] is not None and r.perms[i][r.ans[i]] != q.answer]
                out["mistakes"] = [_open(q, r, i) for i, q in enumerate(qs) if i in bad]
        return out


async def quiz(req, d, ses) -> dict:
    """Videodagi savolga javob. L.QUIZ_TRIES marta xato bo'lsa yoki to'g'ri topilsa, javob va izoh ochiladi."""
    async with Session() as s:
        t = (await s.execute(select(LearnTopic).where(LearnTopic.code == str(d.get("code", ""))[:20], LearnTopic.active))).scalar_one_or_none()
    vs, v, i, a, n = _videos(t) if t else [], d.get("v", 0), d.get("i"), d.get("a"), d.get("n")
    qs = vs[v]["quiz"] if type(v) is int and 0 <= v < len(vs) else []
    if type(i) is not int or not 0 <= i < len(qs) or type(a) is not int or type(n) is not int:
        return {"error": "Savol topilmadi"}
    ok = a == qs[i]["a"]
    return {"ok": True, "right": ok, **({"a": qs[i]["a"], "s": qs[i].get("s") or ""} if ok or n >= L.QUIZ_TRIES else {})}


_pdf: dict[str, bytes] = {}                                   # oxirgi 12 ta PDF xotirada: Telegramdan qayta tortilmaydi


async def pdf(req: web.Request) -> web.Response:
    if WA.limited(("pdf", WA.ip(req)), 60, 600):
        return web.Response(text="Juda ko'p so'rov. Birozdan keyin urining.", status=429)
    async with Session() as s:
        t = (await s.execute(select(LearnTopic).where(LearnTopic.code == req.match_info["code"], LearnTopic.active))).scalar_one_or_none()
    fid = (t.content or {}).get("pdf") if t else None
    if not fid:
        return web.Response(text="PDF topilmadi", status=404)
    if fid not in _pdf:
        try:
            data = (await req.app["bot"].download(fid)).read()
        except Exception:
            return web.Response(text="PDF hozir ochilmadi. Birozdan keyin urining.", status=502)
        while len(_pdf) >= 12:
            _pdf.pop(next(iter(_pdf)))
        _pdf[fid] = data
    return web.Response(body=_pdf[fid], content_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="{t.code}.pdf"', "X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=600"})


async def step(req, d, ses) -> dict:
    """Video dars oxirigacha ko'rildi."""
    kind = {"dars": "lesson"}.get(d.get("kind"))
    async with Session() as s:
        t = (await s.execute(select(LearnTopic).where(LearnTopic.code == str(d.get("code", ""))[:20]))).scalar_one_or_none()
        if not kind or not t or not _lesson(t):
            return {"error": "Bu qadam hali to'ldirilmagan"}
        setattr(await _prog(s, ses.tg_id, t.code), kind, 1)
        await s.commit()
    return {"ok": True}


async def note(req, d, ses) -> dict:
    """Mavzu ichidan yozilgan kamchilik yoki taklif: bazaga tushadi va rahbarga botda boradi."""
    text, place = str(d.get("text", "")).strip()[:1000], " ".join(str(d.get("place", "")).split())[:200]
    if len(text) < 3:
        return {"error": "Nima noto'g'ri yoki nima yetishmasligini yozing."}
    async with Session() as s:
        t = (await s.execute(select(LearnTopic).where(LearnTopic.code == str(d.get("code", ""))[:20], LearnTopic.active))).scalar_one_or_none()
        if not t:
            return {"error": "Mavzu topilmadi"}
        day = datetime.now() - timedelta(days=1)
        if (await s.execute(select(func.count(LearnNote.id)).where(LearnNote.tg_id == ses.tg_id, LearnNote.created_at > day))).scalar() >= 20:
            return {"error": "Bugun ko'p yozdingiz. Ertaga davom etasiz."}
        s.add(LearnNote(tg_id=ses.tg_id, name=ses.name, topic=t.code, place=place, text=text, created_at=datetime.now()))
        await s.commit()
    from app.bot.learn_load import tell_note
    await tell_note(req.app["bot"], t.code, t.title, ses.name, place, text)
    return {"ok": True}


async def open_topic(req, d, ses) -> dict:
    async with Session() as s:
        t = (await s.execute(select(LearnTopic.code).where(LearnTopic.code == str(d.get("code", ""))[:20]))).scalar()
        if not t:
            return {"error": "Mavzu topilmadi"}
        (await _prog(s, ses.tg_id, t)).opened = True
        await s.commit()
    return {"ok": True}


async def way(req, d, ses) -> dict:
    """Kirish yo'lidagi tanlov. Kabinetda milliy sertifikat darajasi qo'yilgan bo'lsa, u saqlanadi, faqat fani yangilanadi."""
    async with Session() as s:
        v = W.clean(d, await _ways(s, (await _tracks(s))[1]))
        if not v:
            return {"error": "Tanlov eskirgan. Boshidan tanlang."}
        await _put(s, f"lrn:{ses.tg_id}", {**await _pref(s, ses.tg_id), "way": v})
        g = await s.get(Setting, f"goal:{ses.tg_id}")
        if g and v["why"] == "milliy" and (g.value or {}).get("exam") == "milliy":
            g.value = {**g.value, "fan": v["f"]}
        await s.commit()
    return {"ok": True, "way": v}


async def wish(req, d, ses) -> dict:
    """Hali yo'q fan: qo'shilganda botda xabar beriladi (app/bot/wish.py)."""
    l = d.get("list")
    if not isinstance(l, list) or any(x not in G.ALL_SUBJECTS for x in l):
        return {"error": "Fan noto'g'ri"}
    async with Session() as s:
        await _put(s, f"wish:{ses.tg_id}", {"list": [f for f in G.ALL_SUBJECTS if f in l]})
        await s.commit()
    return {"ok": True}


async def _put(s, key: str, v: dict) -> None:
    row = await s.get(Setting, key)
    if row:
        row.value = v
    else:
        s.add(Setting(key=key, value=v))


# ======================= mashq va testlar =======================
async def _run_qs(s, r: LearnRun) -> list[LearnQuestion]:
    m = {q.id: q for q in (await s.execute(select(LearnQuestion).where(LearnQuestion.id.in_(r.qids)))).scalars()}
    return [m[i] for i in r.qids]


def _shown(q: LearnQuestion, pm: list) -> dict:
    return {"q": q.text, "o": [q.options[j] for j in pm], "t": q.sub or "", "fig": q.figure or ""}


def _open(q: LearnQuestion, r: LearnRun, i: int) -> dict:
    """Savol javobi va yechimi bilan (faqat javob berilgan yoki topshirilgandan keyin)."""
    return {**_shown(q, r.perms[i]), "c": q.link or q.topic, "m": r.ans[i], "a": r.perms[i].index(q.answer), "s": q.solution or ""}


async def _own(s, kind: str, ref: str) -> LearnTest | None:
    """Fayl bilan yuklangan bo'lim nazorati (m2:5) yoki sinov imtihoni (m2:1)."""
    t = await s.get(LearnTest, ("im:" if kind == "imtihon" else "nz:") + ref) if kind in ("nazorat", "imtihon") else None
    return t if t and t.active else None


def _close(r: LearnRun, qs: list, at: datetime) -> None:
    r.correct = sum(a is not None and pm[a] == q.answer for q, pm, a in zip(qs, r.perms, r.ans))
    r.finished_at = at


async def _choose(s, kind: str, ref: str, seen: set[int], tg: int | None = None) -> list[LearnQuestion]:
    ts = await _topics(s)
    if kind in ("mashq", "test"):
        rows = await _bank(s, [ref] if any(t.code == ref for t in ts) else [])
        task, bank = L.split(rows)
        if kind == "mashq":
            return task
        return L.pick(bank, L.N_EXIT, seen) if len(bank) >= L.MIN_EXIT else []
    if kind == "takror":
        rows = await _bank(s, [t.code for t in ts])
        due = (await _due(s, tg, {q.topic for q in rows}))[:L.REVIEW_TOPICS]
        return [q for p in due for q in L.pick([q for q in rows if q.topic == p.topic], L.REVIEW_EACH, seen)]
    k, _, n = ref.partition(":")
    if kind in ("nazorat", "imtihon"):
        t = await _own(s, kind, ref)
        rows = await _bank(s, [t.code]) if t else []
        if rows:                                                  # tayyor yuklangan test: hammasi berilsa, fayldagi tartibda
            return L.spread(rows, t.count, seen) if t.count and t.count < len(rows) else rows
        if kind == "imtihon":
            return []
        rows = await _bank(s, [t.code for t in ts if t.track == k and str(t.sec_n) == n])
        if len(rows) < L.MIN_SECTION or sum(t.track == k and str(t.sec_n) == n for t in ts) < 2:
            return []
        first = min(t.pos for t in ts if t.track == k and str(t.sec_n) == n)
        old = L.spread(await _bank(s, [t.code for t in ts if t.track == k and t.pos < first]), L.N_BACK, seen)
        return L.spread(rows, L.N_SECTION - len(old), seen) + old     # oxirida oldingi bo'limlardan takrorlash
    if kind == "namuna":
        return [q for q in await _bank(s, [t.code for t in ts]) if q.sample][:L.N_SAMPLE]
    codes = [t.code for t in ts if t.track == k]
    rows = await _bank(s, codes)
    if kind == "variant":
        return L.spread(rows, L.N_FULL, seen) if len(rows) >= 10 else []
    by = {c: L.pick([q for q in rows if q.topic == c], 1, seen) for c in codes}           # daraja: har mavzudan bittadan
    have = [c for c in codes if by[c]]
    if len(have) < L.MIN_LEVEL:
        return []
    stepn = max(1, len(have) / L.N_LEVEL)
    return [by[have[int(i * stepn)]][0] for i in range(min(L.N_LEVEL, len(have)))]


async def run_start(req, d, ses) -> dict:
    kind, ref = d.get("kind"), re.sub(r"[^a-z0-9:\-]", "", str(d.get("ref", "")))[:20]
    if kind not in KINDS:
        return {"error": "Noto'g'ri so'rov"}
    tg = ses.tg_id if ses else None
    if not tg and kind not in GUEST:
        return {"error": "Avval kiring", "login": True}
    async with Session() as s:
        r, seen = None, set()
        if tg:
            old = (await s.execute(select(LearnRun).where(LearnRun.tg_id == tg, LearnRun.kind == kind, LearnRun.ref == ref)
                                   .order_by(LearnRun.id.desc()).limit(20))).scalars().all()
            r = next((x for x in old if not x.finished_at and (not x.ends_at or x.ends_at > datetime.now())), None)
            seen = {q for x in (await s.execute(select(LearnRun.qids).where(LearnRun.tg_id == tg).order_by(LearnRun.id.desc()).limit(60))).scalars() for q in x}
        elif d.get("run"):                                       # kirmagan odam: sahifa yangilansa davom etadi
            r = await _find(s, d, None)
            r = None if not r or r.finished_at or r.kind != kind or r.ref != ref else r
        if not r:
            qs = await _choose(s, kind, ref, seen, tg)
            if not qs:
                return {"ok": True, "empty": True}
            now, own = datetime.now(), await _own(s, kind, ref)
            mins = own.minutes if own else None
            if kind == "variant" or (kind == "imtihon" and not mins):
                mins = L.minutes(len(qs))
            r = LearnRun(token=secrets.token_hex(12), tg_id=tg, kind=kind, ref=ref, qids=[q.id for q in qs],
                         perms=[L.perm(len(q.options)) for q in qs], ans=[None] * len(qs), flags=[], created_at=now,
                         ends_at=now + timedelta(minutes=mins) if mins else None)
            s.add(r)
            await s.commit()
        qs = await _run_qs(s, r)
        live = kind in LIVE
        return {"ok": True, "run": r.token, "kind": kind, "ref": ref, "live": live, "flags": r.flags or [],
                "left": max(0, int((r.ends_at - datetime.now()).total_seconds())) if r.ends_at else None,
                "qs": [{**_shown(q, r.perms[i]), **({"m": r.ans[i]} if r.ans[i] is not None else {}),
                        **({"a": r.perms[i].index(q.answer), "s": q.solution or ""} if live and r.ans[i] is not None else {})}
                       for i, q in enumerate(qs)]}


async def _find(s, d, ses, lock: bool = False) -> LearnRun | None:
    q = select(LearnRun).where(LearnRun.token == str(d.get("run", ""))[:40])
    r = (await s.execute(q.with_for_update() if lock else q)).scalar_one_or_none()
    return r if r and (r.tg_id is None or (ses and ses.tg_id == r.tg_id)) else None


async def run_answer(req, d, ses) -> dict:
    async with Session() as s:
        r = await _find(s, d, ses, lock=True)
        if not r or r.finished_at:
            return {"error": "Test topilmadi yoki topshirilgan"}
        if r.ends_at and datetime.now() > r.ends_at + timedelta(seconds=10):
            return {"error": "Vaqt tugadi", "over": True}
        if isinstance(d.get("flags"), list):
            r.flags = sorted({int(x) for x in d["flags"][:len(r.qids)] if isinstance(x, int) and 0 <= x < len(r.qids)})
        i, a = d.get("i"), d.get("a")
        out: dict = {"ok": True}
        if a is not None:
            if type(i) is not int or not 0 <= i < len(r.qids) or type(a) is not int or not 0 <= a < len(r.perms[i]):
                return {"error": "Noto'g'ri javob"}
            live = r.kind in LIVE
            if not (live and r.ans[i] is not None):               # mashqda birinchi javob hisoblanadi
                r.ans = [a if j == i else x for j, x in enumerate(r.ans)]
            if live:
                q = await s.get(LearnQuestion, r.qids[i])
                out |= {"m": r.ans[i], "a": r.perms[i].index(q.answer), "s": q.solution or ""}
            if r.kind == "mashq" and r.tg_id:
                p = await _prog(s, r.tg_id, r.ref)
                p.practice = max(p.practice or 0, sum(x is not None for x in r.ans) / len(r.ans))
        await s.commit()
        return out


async def run_finish(req, d, ses) -> dict:
    async with Session() as s:
        r = await _find(s, d, ses, lock=True)
        if not r:
            return {"error": "Test topilmadi"}
        if not r.finished_at:
            qs = await _run_qs(s, r)
            _close(r, qs, datetime.now())
            if r.kind == "test" and r.tg_id:
                p, v = await _prog(s, r.tg_id, r.ref), L.percent(r.correct, len(qs))
                p.best = max(p.best or 0, v)
                if v >= L.PASS and not p.passed_at:
                    p.passed_at = r.finished_at
                    p.rev_stage, p.rev_due = 0, date.today() + timedelta(days=L.REVIEW[0])
            if r.kind == "mashq" and r.tg_id:
                (await _prog(s, r.tg_id, r.ref)).practice = 1
            if r.kind == "takror" and r.tg_id:
                good: dict = {}
                for q, pm, a in zip(qs, r.perms, r.ans):
                    good[q.topic] = good.get(q.topic, True) and a is not None and pm[a] == q.answer
                for code, ok in good.items():
                    p = await _prog(s, r.tg_id, code)
                    p.rev_stage, days = L.review_next(p.rev_stage or 0, ok)
                    p.rev_due = date.today() + timedelta(days=days) if days else None
            await s.commit()
    return {"ok": True, "run": r.token}


async def run_result(req, d, ses) -> dict:
    async with Session() as s:
        r = await _find(s, d, ses)
        if not r or not r.finished_at:
            return {"error": "Natija topilmadi"}
        qs = await _run_qs(s, r)
        items = [_open(q, r, i) for i, q in enumerate(qs)]
        out = {"ok": True, "kind": r.kind, "ref": r.ref, "g": r.correct, "n": len(qs), "p": L.percent(r.correct, len(qs)), "items": items}
        if r.kind == "daraja":
            order = [t.code for t in await _topics(s) if t.track == r.ref]
            asked = [q.topic for q in qs]
            start = L.start_topic(order, {x["c"] for x in items if x["m"] != x["a"]})
            if not start:                                     # hammasi to'g'ri: so'ralgan eng oxirgi mavzudan keyingisi
                k = max(order.index(c) for c in asked if c in order) if any(c in order for c in asked) else -1
                start = order[min(k + 1, len(order) - 1)]
            out["start"] = start
        return out


def add_routes(app: web.Application) -> None:
    P = lambda path, fn, need=False, rate=None: app.router.add_post("/s/api/" + path, WA.guard(fn, need, rate))   # noqa: E731
    app.router.add_get("/s/pdf/{code:[a-z0-9]{2}-[0-9]{2,3}}", pdf)
    P("me", me)
    P("topic", topic)
    P("step", step, True)
    P("open", open_topic, True)
    P("way", way, True)
    P("wish", wish, True)
    P("quiz", quiz, rate=("quiz", 3000, 600))
    P("run/start", run_start, rate=("run", 600, 600))                 # butun sinf bitta Wi-Fi manzilidan ishlaydi
    P("note", note, True, rate=("note", 200, 600))
    P("run/answer", run_answer)
    P("run/finish", run_finish)
    P("run/result", run_result)
