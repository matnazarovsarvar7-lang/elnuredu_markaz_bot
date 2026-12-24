"""Guruh testini ONLINE yechish: o'quvchi o'z nomiga chiqqan testni o'z yoki ota-onasining sahifasidan (Mini App) yechadi.

Mantiq (bot ham, Mini App ham shu funksiyalardan foydalanadi):
  • Test tasdiqlangach har o'quvchiga shaxsiy varaq bor (variant, savollar tartibi, javob tartibi aralashtirilgan, kalit).
  • Xodim «🌐 Onlayn ochish» qiladi: davomiylik (daqiqa) + yopilish vaqti. O'quvchi/ota-ona xabar oladi.
  • Boshlaganda savollar FAQAT shu paytda beriladi (kalitsiz); vaqt serverda: min(yopilish, boshlash + davomiylik).
  • Javoblar har belgilashda `draft` ga saqlanadi (internet uzilsa davom etadi). Bir marta topshiriladi.
  • Muddat tugasa — saqlangan javoblar bilan avtomatik yakunlanadi (`finalize_job`).
  • Ball darhol ko'rinadi; to'g'ri javoblar va xatolar tahlili test yopilgach ochiladi.
  • Natija oddiy qog'oz testi bilan bir xil: `TestPaper.answers/correct` → nazoratni yakunlash → ota-onaga natija.
"""
from __future__ import annotations

import logging
import re
import zlib
from datetime import datetime, timedelta

from sqlalchemy import select

from app import services as S
from app.bot import tests_flow as TF
from app.db.models import Enrollment, Group, Staff, Student, Test, TestPaper, TestQuestion
from app.db.session import Session
from app.logic import papers as P

log = logging.getLogger("test_online")
MIN_MINUTES, MAX_MINUTES = 5, 180
GRACE_SEC = 20                                   # tarmoq kechikishi uchun


def now() -> datetime:
    """Mahalliy vaqt (naive) — bazada shunday saqlanadi."""
    return TF.now().replace(tzinfo=None)


def cfg(t: Test) -> dict | None:
    return (t.meta or {}).get("online")


def is_open(t: Test, at: datetime | None = None) -> bool:
    c = cfg(t)
    return bool(c and not c.get("closed") and datetime.fromisoformat(c["close"]) > (at or now()))


def deadline(t: Test, p: TestPaper) -> datetime | None:
    c = cfg(t)
    if not c:
        return None
    end = datetime.fromisoformat(c["close"])
    if c.get("closed_at"):
        end = min(end, datetime.fromisoformat(c["closed_at"]))
    return min(end, p.started_at + timedelta(minutes=int(c["minutes"]))) if p.started_at else end


def state_of(t: Test, p: TestPaper, at: datetime | None = None) -> str:
    """new | going | done | missed (muddati o'tdi, hech narsa topshirmagan)."""
    at = at or now()
    if p.via == "missed":                      # muddatida kirmagan — natija 0 qo'yilgan
        return "missed"
    if p.answers and not p.absent:
        return "done"
    if p.started_at and at < deadline(t, p):
        return "going"
    if not is_open(t, at):
        return "missed"
    return "new"


def spent_seconds(t: Test, p: TestPaper) -> int | None:
    """O'quvchi testga sarflagan vaqt (soniya): boshlagandan topshirguncha. Vaqt tugab avtomatik yakunlangan bo'lsa —
    avtomatik yakunlash kechikishi hisobga olinmaydi (muddatgacha). Kirmagan/hali yechayotgan bo'lsa None."""
    if p.via != "online" or not p.started_at or not p.submitted_at or not p.answers:
        return None
    end = p.submitted_at
    dl = deadline(t, p)
    if dl and end > dl:
        end = dl
    return max(0, int((end - p.started_at).total_seconds()))


def timed_out(t: Test, p: TestPaper) -> bool:
    """Vaqt tugagani uchun avtomatik topshirilganmi (o'quvchi o'zi «Topshirish» bosmagan)."""
    dl = deadline(t, p)
    return bool(p.via == "online" and p.submitted_at and dl and p.submitted_at >= dl - timedelta(seconds=GRACE_SEC))


def fmt_dur(sec: int | None) -> str:
    """73 -> «1 daq 13 s», 45 -> «45 s», 1500 -> «25 daq»."""
    if sec is None:
        return "—"
    m, r = divmod(int(sec), 60)
    if m == 0:
        return f"{r} s"
    return f"{m} daq" + (f" {r} s" if r else "")


async def results(s, t: Test) -> dict:
    """Yopilgan (yoki ochiq) onlayn testning natijalari: har o'quvchi uchun ball, foiz va sarflangan vaqt.
    Foizlar aniq kasr bilan hisoblanadi (1 xona), saralash: foiz kamayish, teng bo'lsa tezroq topshirgan yuqorida."""
    from fractions import Fraction
    rows = []
    for p, e in (await s.execute(select(TestPaper, Enrollment).join(Enrollment, Enrollment.id == TestPaper.enrollment_id)
                                 .where(TestPaper.test_id == t.id))).all():
        stu = await s.get(Student, e.student_id)
        n = len(p.key)
        st = state_of(t, p) if cfg(t) else "new"
        got = bool(p.answers) and not p.absent
        c = p.correct if got and p.correct is not None else (0 if p.via == "missed" else None)
        pct = float(round(Fraction(100 * c, n), 1)) if (c is not None and n) else None
        sec = spent_seconds(t, p) if st == "done" else None
        rows.append({"pid": p.id, "name": stu.full_name, "state": st, "correct": c, "n": n, "pct": pct, "secs": sec,
                     "dur": fmt_dur(sec), "auto": bool(sec is not None and timed_out(t, p)),
                     "leaves": p.leaves or 0, "start": f"{p.started_at:%H:%M}" if p.started_at else None,
                     "end": f"{p.submitted_at:%H:%M}" if p.submitted_at and st == "done" else None})
    rows.sort(key=lambda r: (-(r["pct"] if r["pct"] is not None else -1), r["secs"] if r["secs"] is not None else 10**9, r["name"]))
    done = [r for r in rows if r["state"] == "done"]
    secs = [r["secs"] for r in done if r["secs"] is not None]
    summ = {"total": len(rows), "done": len(done), "avg": (float(round(Fraction(sum(Fraction(100 * r["correct"], r["n"]) for r in done if r["n"]), len(done)), 1)) if done else None),
            "avg_secs": int(round(sum(secs) / len(secs))) if secs else None,
            "fast": min(done, key=lambda r: r["secs"] if r["secs"] is not None else 10**9)["name"] if secs else None,
            "slow": max(done, key=lambda r: r["secs"] if r["secs"] is not None else -1)["name"] if secs else None,
            "min_secs": min(secs) if secs else None, "max_secs": max(secs) if secs else None,
            "auto": sum(1 for r in done if r["auto"]), "minutes": (cfg(t) or {}).get("minutes")}
    return {"rows": rows, "sum": summ}


# ---------------- xodim tomoni ----------------
async def open_online(bot, tg: int, tid: int, minutes: int, close_at: datetime) -> dict:
    """Testni onlayn ochish (rahbar / o'qituvchi). Qaytaradi {"err"} yoki {"ok", "n"} (xabar yuborilganlar)."""
    try:
        minutes = int(minutes)
    except (TypeError, ValueError):
        return {"err": "Davomiylik noto'g'ri."}
    if not MIN_MINUTES <= minutes <= MAX_MINUTES:
        return {"err": f"Davomiylik {MIN_MINUTES}–{MAX_MINUTES} daqiqa bo'lsin."}
    if not now() < close_at <= now() + timedelta(days=30):
        return {"err": "Yopilish vaqti kelajakda (30 kungacha) bo'lsin."}
    async with Session() as s:
        t = await s.get(Test, tid)
        st = await TF._staff(s, tg)
        if not t or not await TF._can_review(s, st, t):
            return {"err": "Bu testni ochish huquqingiz yo'q."}
        if t.status != "tasdiq":
            return {"err": "Test hali tasdiqlanmagan."}
        ps = list((await s.execute(select(TestPaper).where(TestPaper.test_id == tid))).scalars())
        if not ps:
            return {"err": "Varaqlar hali tayyor emas."}
        if t.exam_id:
            from app.db.models import Exam
            ex = await s.get(Exam, t.exam_id)
            if ex and ex.status == "otdi":
                return {"err": "Nazorat yakunlangan."}
        old = cfg(t)
        t.meta = {**(t.meta or {}), "online": {"open": now().isoformat(timespec="minutes"),
                                               "close": close_at.isoformat(timespec="minutes"), "minutes": minutes,
                                               "by": st.id, "reopen": bool(old)}}
        await S.audit(s, st, "test_online", test=tid, minutes=minutes, close=close_at.isoformat(timespec="minutes"))
        g = await s.get(Group, t.group_id)
        topic, gname = t.topic, g.name
        for p in ps:                                            # oldin 0 qo'yilganlar — qayta imkoniyat
            if p.via == "missed":
                p.answers = p.draft = p.correct = p.started_at = p.submitted_at = p.via = None
        todo = [p for p in ps if not p.answers]
        sids = []
        for p in todo:
            e = await s.get(Enrollment, p.enrollment_id)
            sids.append((e.student_id, p.id))
        await s.commit()
    sent, unreached = await _notify_open(bot, sids, topic, gname, minutes, close_at)
    return {"ok": True, "n": len(todo), "sent": sent, "unreached": unreached}


async def _notify_open(bot, sids: list[tuple[int, int]], topic: str, gname: str, minutes: int, close_at: datetime) -> tuple[int, list[str]]:
    """(yuborilgan xabarlar soni, xabar BORMAGAN o'quvchilar — ota-ona/o'zi botga ulanmagan yoki bloklagan)."""
    from aiogram.types import InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, WebAppInfo
    from app.bot.notify import send
    from app.family_api import family_url
    base = family_url()
    sent, unreached = 0, []
    async with Session() as s:
        for sid, pid in sids:
            stu = await s.get(Student, sid)
            tgs = list(dict.fromkeys(await S.parent_tg_ids(s, sid)))
            text = (f"📝 <b>Onlayn test</b> · {gname}\n{stu.full_name} uchun yangi test: <b>{topic}</b>\n"
                    f"⏱ {minutes} daqiqa · 📅 {close_at:%d.%m %H:%M} gacha yechish mumkin.\n"
                    "Boshlagach vaqt to'xtamaydi — tinch joyda, tayyor bo'lganda boshlang. Bitta urinish.\n"
                    f"⚠️ {close_at:%d.%m %H:%M} gacha topshirilmasa, natija 0 ball bo'ladi.\n"
                    "📵 Savollarni skrinshot/rasmga olish va tarqatish taqiqlanadi: ekranda ism suv belgisi bor, "
                    "ilovadan chiqishlar ustozga ko'rinadi.")
            kb = IM(inline_keyboard=[[IB(text="▶️ Testga o'tish", web_app=WebAppInfo(url=f"{base}?tab=test"))]]) if base else None
            ok = 0
            for tgt in tgs:
                ok += bool(await send(bot, tgt, text, reply_markup=kb))
            sent += ok
            if not ok:
                unreached.append(stu.full_name)
    return sent, unreached


async def progress(s, t: Test) -> dict:
    ps = list((await s.execute(select(TestPaper).where(TestPaper.test_id == t.id))).scalars())
    at = now()
    out = {"total": len(ps), "new": 0, "going": 0, "done": 0, "missed": 0}
    for p in ps:
        out[state_of(t, p, at) if cfg(t) else "new"] += 1
    c = cfg(t)
    return {**out, "open": is_open(t, at), "close": c["close"] if c else None, "minutes": c["minutes"] if c else None,
            "configured": bool(c)}


async def reachable(s, sid: int) -> bool:
    """O'quvchiga (ota-onasi yoki o'zi orqali) botda xabar yetib boradimi."""
    return bool(await S.parent_tg_ids(s, sid))


async def candidates(s, t: Test) -> list[dict]:
    """Guruhda bor, lekin bu testda varag'i yo'q o'quvchilar (keyin qo'shilganlar, yangi kelganlar)."""
    have = {p.enrollment_id for p in (await s.execute(select(TestPaper).where(TestPaper.test_id == t.id))).scalars()}
    out = []
    for e in await S.group_members(s, t.group_id, now().date()):
        if e.id not in have:
            out.append({"eid": e.id, "name": e.student.full_name})
    return sorted(out, key=lambda x: x["name"])


async def add_student(bot, tg: int, tid: int, eid: int) -> dict:
    """Tasdiqlangan onlayn testga yana bitta o'quvchi qo'shish: shaxsiy varaq tuziladi; test ochiq bo'lsa — xabar boradi."""
    async with Session() as s:
        t = await s.get(Test, tid)
        st = await TF._staff(s, tg)
        if not t or not await TF._can_review(s, st, t):
            return {"err": "Bu testga o'quvchi qo'shish huquqingiz yo'q."}
        if t.status != "tasdiq" or (t.meta or {}).get("mode") != "online":
            return {"err": "Bu onlayn tasdiqlangan test emas."}
        e = await s.get(Enrollment, eid)
        if not e or e.group_id != t.group_id:
            return {"err": "O'quvchi bu guruhda emas."}
        if (await s.execute(select(TestPaper.id).where(TestPaper.test_id == tid, TestPaper.enrollment_id == eid))).first():
            return {"err": "Bu o'quvchi testda allaqachon bor."}
        base = list((await s.execute(select(TestPaper).where(TestPaper.test_id == tid).order_by(TestPaper.id))).scalars())
        if not base:
            return {"err": "Varaqlar hali tayyor emas."}
        qs = list((await s.execute(select(TestQuestion).where(TestQuestion.test_id == tid))).scalars())
        by_id = {}
        for q in qs:
            by_id.setdefault(q.qid, q)
        src = base[eid % len(base)]                      # boshqa o'quvchining savollar to'plami, aralashtirib beriladi
        vq = [by_id[i] for i in src.qids if i in by_id]
        if len(vq) != len(src.qids):
            return {"err": "Savollar to'plami to'liq emas."}
        pp = P.make_paper(src.variant, vq, seed=zlib.crc32(f"{tid}:{eid}:add".encode()))
        paper = TestPaper(test_id=tid, enrollment_id=eid, code=f"T{tid}-{len(base) + 1:02d}", variant=src.variant,
                          qids=pp.qids, perms=pp.perms, key=pp.key)
        s.add(paper)
        await S.audit(s, st, "test_add_student", test=tid, enrollment=eid)
        await s.flush()
        pid, name = paper.id, (await s.get(Student, e.student_id)).full_name
        sid, topic = e.student_id, t.topic
        g = await s.get(Group, t.group_id)
        c = cfg(t)
        await s.commit()
    sent, unreached = 0, []
    if c and is_open(t):
        sent, unreached = await _notify_open(bot, [(sid, pid)], topic, g.name, c["minutes"], datetime.fromisoformat(c["close"]))
    return {"ok": True, "name": name, "sent": sent, "unreached": unreached, "open": bool(c and is_open(t))}


async def reset_attempt(tg: int, pid: int) -> dict:
    """Texnik muammo: o'quvchi urinishini qayta ochish (javoblar tozalanadi)."""
    async with Session() as s:
        p = await s.get(TestPaper, pid)
        t = await s.get(Test, p.test_id) if p else None
        if not t or not await TF._can_review(s, await TF._staff(s, tg), t):
            return {"err": "Huquq yo'q."}
        if not is_open(t):
            return {"err": "Test yopilgan — avval qayta oching."}
        p.started_at = p.submitted_at = p.answers = p.draft = p.correct = None
        p.via, p.leaves = None, 0
        await s.commit()
    return {"ok": True}


async def close_now(bot, tg: int, tid: int) -> dict:
    async with Session() as s:
        t = await s.get(Test, tid)
        if not t or not await TF._can_review(s, await TF._staff(s, tg), t):
            return {"err": "Huquq yo'q."}
        c = cfg(t)
        if not c:
            return {"err": "Test onlayn ochilmagan."}
        t.meta = {**t.meta, "online": {**c, "closed": True, "closed_at": now().isoformat(timespec="minutes")}}
        await s.commit()
    await finalize_test(bot, tid)
    return {"ok": True}


# ---------------- o'quvchi / ota-ona tomoni ----------------
async def _allowed_sids(s, tg: int) -> list[int]:
    who = await S.who_by_tg(s, tg)
    if who.parent:
        return [c.id for c in who.parent.children]
    if who.student:
        return [who.student.id]
    return []


async def _my_paper(s, tg: int, pid: int) -> tuple[TestPaper, Test, Enrollment] | None:
    p = await s.get(TestPaper, pid)
    if not p:
        return None
    e = await s.get(Enrollment, p.enrollment_id)
    if not e or e.student_id not in await _allowed_sids(s, tg):
        return None
    t = await s.get(Test, p.test_id)
    return (p, t, e) if t and cfg(t) else None


async def my_tests(s, tg: int) -> list[dict]:
    """Farzand(lar)ning onlayn testlari: ochiq yoki yaqinda yopilgan (14 kun)."""
    at = now()
    sids = await _allowed_sids(s, tg)
    if not sids:
        return []
    rows = (await s.execute(select(TestPaper, Test, Enrollment, Group, Student)
                            .join(Test, Test.id == TestPaper.test_id).join(Enrollment, Enrollment.id == TestPaper.enrollment_id)
                            .join(Group, Group.id == Test.group_id).join(Student, Student.id == Enrollment.student_id)
                            .where(Enrollment.student_id.in_(sids)).order_by(Test.id.desc()))).all()
    out = []
    for p, t, e, g, stu in rows:
        c = cfg(t)
        if not c:
            continue
        end = datetime.fromisoformat(c["close"])
        if not is_open(t, at) and at - end > timedelta(days=14):
            continue
        stt = state_of(t, p, at)
        item = {"pid": p.id, "kid": stu.id, "name": stu.full_name, "group": g.name, "topic": t.topic, "n": len(p.key),
                "minutes": int(c["minutes"]), "close": f"{end:%d.%m %H:%M}", "state": stt, "open": is_open(t, at),
                "close_in": max(0, int((end - at).total_seconds()))}
        if stt == "going":
            item["left"] = max(0, int((deadline(t, p) - at).total_seconds()))
        if stt == "missed":
            item.update(correct=0, pct=0)
        if stt == "done":
            item.update(correct=p.correct, pct=round(100 * (p.correct or 0) / len(p.key)), review=not is_open(t, at))
        out.append(item)
    return out


async def _questions(s, p: TestPaper) -> list[dict]:
    qs = {q.qid: q for q in (await s.execute(select(TestQuestion).where(TestQuestion.test_id == p.test_id))).scalars()}
    out = []
    for i, (qid, perm) in enumerate(zip(p.qids, p.perms), 1):
        q = qs[qid]
        out.append({"n": i, "text": q.text, "options": [q.options[j] for j in perm], "fig": q.figure or ""})
    return out


async def begin(tg: int, pid: int) -> dict:
    """Testni boshlash yoki davom ettirish. Qaytaradi savollar (kalitsiz), saqlangan javoblar va qolgan soniya."""
    async with Session() as s:
        r = await _my_paper(s, tg, pid)
        if not r:
            return {"err": "Test topilmadi."}
        p, t, e = r
        at = now()
        stt = state_of(t, p, at)
        if stt == "done":
            return {"err": "Bu test allaqachon topshirilgan."}
        if stt == "missed":
            return {"err": "Test yopilgan."}
        if not p.started_at:
            p.started_at, p.via = at, "online"
            await s.commit()
        left = int((deadline(t, p) - at).total_seconds())
        return {"ok": True, "pid": p.id, "topic": t.topic, "n": len(p.key), "left": left,
                "answers": (p.draft or "-" * len(p.key)), "questions": await _questions(s, p)}


def _clean(answers: str, n: int) -> str | None:
    a = (answers or "").upper()
    if len(a) != n or re.search(r"[^ABCD\-]", a):
        return None
    return a


async def save(tg: int, pid: int, answers: str, leaves: int = 0) -> dict:
    async with Session() as s:
        r = await _my_paper(s, tg, pid)
        if not r:
            return {"err": "Test topilmadi."}
        p, t, _ = r
        a = _clean(answers, len(p.key))
        if state_of(t, p) != "going" or not a:
            return {"err": "Vaqt tugagan yoki javoblar noto'g'ri.", "over": state_of(t, p) != "going"}
        p.draft = a
        p.leaves = max(p.leaves or 0, min(int(leaves or 0), 999))
        await s.commit()
    return {"ok": True}


async def _grade(s, p: TestPaper, answers: str) -> None:
    p.answers, p.absent, p.scanned, p.via = answers, False, False, "online"
    p.correct, p.submitted_at, p.unsure = P.score(answers, p.key), now(), None
    p.draft = answers


async def submit(tg: int, pid: int, answers: str | None = None, leaves: int = 0) -> dict:
    async with Session() as s:
        r = await _my_paper(s, tg, pid)
        if not r:
            return {"err": "Test topilmadi."}
        p, t, _ = r
        if p.answers and not p.absent:
            return {"err": "Bu test allaqachon topshirilgan."}
        n = len(p.key)
        a = _clean(answers, n) if answers is not None else None
        if p.started_at and now() > deadline(t, p) + timedelta(seconds=GRACE_SEC):
            a = None                       # muddatdan keyin kelgan javoblar qabul qilinmaydi — faqat oldin saqlangani
        if a is None:
            a = p.draft or "-" * n                         # vaqt tugagan bo'lsa — oxirgi saqlangani
        if not p.started_at:
            return {"err": "Test boshlanmagan."}
        p.leaves = max(p.leaves or 0, min(int(leaves or 0), 999))
        await _grade(s, p, a)
        await s.commit()
        return {"ok": True, "correct": p.correct, "n": n, "pct": round(100 * p.correct / n)}


async def result_view(tg: int, pid: int) -> dict:
    """Topshirilgan test: ball darhol; savollar tahlili (to'g'ri javoblar) — test yopilgach."""
    async with Session() as s:
        r = await _my_paper(s, tg, pid)
        if not r:
            return {"err": "Test topilmadi."}
        p, t, _ = r
        if not p.answers:
            return {"err": "Test hali topshirilmagan."}
        n = len(p.key)
        out = {"ok": True, "topic": t.topic, "n": n, "correct": p.correct, "pct": round(100 * p.correct / n),
               "review": not is_open(t), "missed": p.via == "missed"}
        if out["review"]:
            out["topics"] = await paper_topics(s, p)
            qs = await _questions(s, p)
            for q, a, k in zip(qs, p.answers, p.key):
                q["mine"], q["key"] = a, k
            out["questions"] = qs
        return out


# ---------------- kuchli / zaif mavzular ----------------
async def _topic_tally(s, papers: list[TestPaper]) -> dict[str, list]:
    """{mavzu: [to'g'ri, jami]} — javobi kiritilgan varaqlar bo'yicha (savolda mavzu bo'lmasa — o'tkazib yuboriladi)."""
    from collections import defaultdict
    qcache: dict[int, dict] = {}
    out: dict[str, list] = defaultdict(lambda: [0, 0])
    for p in papers:
        if not p.answers or p.absent or p.via == "missed":
            continue
        if p.test_id not in qcache:
            qcache[p.test_id] = {q.qid: q for q in (await s.execute(
                select(TestQuestion).where(TestQuestion.test_id == p.test_id))).scalars()}
        for qid, a, k in zip(p.qids, p.answers, p.key):
            topic = (qcache[p.test_id][qid].topic or "").strip()
            if not topic:
                continue
            out[topic][1] += 1
            out[topic][0] += a == k
    return dict(out)


def _topic_rows(tally: dict[str, list]) -> dict:
    from app.logic import itemstats as I
    rows = sorted(({"name": t, "ok": ok, "n": n, "pct": round(100 * ok / n)} for t, (ok, n) in tally.items() if n),
                  key=lambda r: (-r["pct"], r["name"]))
    strong, weak = I.strong_weak(tally)
    return {"rows": rows, "strong": strong, "weak": weak}


async def paper_topics(s, p: TestPaper) -> dict:
    return _topic_rows(await _topic_tally(s, [p]))


async def kid_profile(s, tg: int, sid: int) -> dict:
    """O'quvchining barcha testlari bo'yicha umumiy kuchli va zaif mavzulari (ota-ona/o'quvchi)."""
    if sid not in await _allowed_sids(s, tg):
        return {"err": "Topilmadi."}
    return await student_profile(s, sid)


async def student_profile(s, sid: int) -> dict:
    ps = list((await s.execute(select(TestPaper).join(Enrollment, Enrollment.id == TestPaper.enrollment_id)
                               .where(Enrollment.student_id == sid, TestPaper.answers.is_not(None)))).scalars())
    valid = sorted((p for p in ps if p.key and not p.absent), key=lambda p: p.id)
    pcts = [100 * (p.correct or 0) / len(p.key) for p in valid]
    tests = {t.id: t for t in (await s.execute(select(Test).where(Test.id.in_({p.test_id for p in valid})))).scalars()} if valid else {}
    hist = [{"topic": tests[p.test_id].topic[:40], "pct": round(100 * (p.correct or 0) / len(p.key)),
             "d": f"{p.submitted_at:%d.%m}" if p.submitted_at else "", "missed": p.via == "missed"} for p in valid[-8:]]
    last3 = pcts[-3:]
    trend = None
    if len(pcts) >= 4:                                   # oxirgi 3 ta o'rtachasi avvalgilardan qancha farq qiladi
        prev = pcts[:-3]
        trend = round(sum(last3) / len(last3) - sum(prev) / len(prev))
    return {"ok": True, "tests": len(pcts), "avg": round(sum(pcts) / len(pcts)) if pcts else None,
            "best": round(max(pcts)) if pcts else None, "history": hist, "trend": trend,
            **_topic_rows(await _topic_tally(s, ps))}


async def group_topics(s, t: Test) -> dict:
    ps = list((await s.execute(select(TestPaper).where(TestPaper.test_id == t.id))).scalars())
    return _topic_rows(await _topic_tally(s, ps))


# ---------------- avtomatik yakunlash va eslatmalar ----------------
async def finalize_test(bot, tid: int) -> int:
    """Muddati o'tgan urinishlarni saqlangan javoblar bilan yakunlaydi. Qaytaradi: yakunlanganlar soni."""
    n = 0
    async with Session() as s:
        t = await s.get(Test, tid)
        if not t or not cfg(t):
            return 0
        at = now()
        for p in (await s.execute(select(TestPaper).where(TestPaper.test_id == tid))).scalars():
            if p.started_at and not p.answers and at >= deadline(t, p):
                await _grade(s, p, p.draft or "-" * len(p.key))
                n += 1
            elif not p.started_at and not p.answers and not p.absent and not is_open(t, at):
                # test yopildi, o'quvchi umuman kirmadi — natija 0 (oq varaq)
                p.answers, p.draft, p.correct, p.via, p.submitted_at, p.unsure = "-" * len(p.key), None, 0, "missed", at, None
                n += 1
        await s.commit()
    return n


async def finalize_job(bot) -> None:
    """Har 5 daqiqada: muddati o'tgan urinishlar yakunlanadi; test yopilganda ustozga xulosa va tahlil ochiladi."""
    from app.bot.notify import send
    async with Session() as s:
        tests = [t for t in (await s.execute(select(Test).where(Test.status == "tasdiq"))).scalars() if cfg(t)]
    for t in tests:
        n = await finalize_test(bot, t.id)
        async with Session() as s:
            t = await s.get(Test, t.id)
            c = cfg(t)
            if is_open(t) or c.get("summary_sent"):
                continue
            ps = list((await s.execute(select(TestPaper).where(TestPaper.test_id == t.id))).scalars())
            names = {}
            for p in ps:
                e = await s.get(Enrollment, p.enrollment_id)
                names[p.id] = (await s.get(Student, e.student_id)).full_name
            done = [p for p in ps if p.answers and p.via != "missed"]
            miss = [names[p.id] for p in ps if not p.answers or p.via == "missed"]
            g = await s.get(Group, t.group_id)
            to = await TF._reviewers(s, t)
            t.meta = {**t.meta, "online": {**c, "summary_sent": True}}
            await s.commit()
        avg = round(sum(100 * (p.correct or 0) / len(p.key) for p in done) / len(done)) if done else 0
        text = (f"🌐 <b>Onlayn test yopildi</b> · {g.name} · {t.topic[:40]}\nTopshirdi: {len(done)}/{len(ps)}"
                + (f" · o'rtacha {avg}%" if done else "")
                + (f"\n❌ Topshirmagan (natija 0): {', '.join(miss[:15])}" + (f" va yana {len(miss) - 15}" if len(miss) > 15 else "") if miss else "")
                + "\n\nTopshirmaganlarga 0 ball qo'yildi. Sababli bo'lsa «🌐 Qayta ochish» qiling (0 bekor bo'ladi); natijalar tayyor bo'lgach "
                  "nazoratni yakunlang (📷 Skaner/Test menyusi → ✅ Yakunlash).")
        from aiogram.types import InlineKeyboardButton as IB, InlineKeyboardMarkup as IM
        kb = IM(inline_keyboard=[[IB(text="📊 Natijalar va sarflangan vaqt", callback_data=f"tor:{t.id}")]])
        for tgt in to:
            await send(bot, tgt, text, reply_markup=kb)
        await _notify_results(bot, t.id)


async def remind_job(bot) -> None:
    """Yopilishiga ~3 soat qolganda topshirmaganlarga eslatma (bir marta)."""
    from app.bot.notify import send
    at = now()
    async with Session() as s:
        tests = [t for t in (await s.execute(select(Test).where(Test.status == "tasdiq"))).scalars() if cfg(t)]
        for t in tests:
            c = cfg(t)
            end = datetime.fromisoformat(c["close"])
            if not is_open(t, at) or c.get("reminded") or not timedelta(0) < end - at <= timedelta(hours=3):
                continue
            ps = [p for p in (await s.execute(select(TestPaper).where(TestPaper.test_id == t.id))).scalars() if not p.answers]
            todo = []
            for p in ps:
                e = await s.get(Enrollment, p.enrollment_id)
                todo.append(e.student_id)
            t.meta = {**t.meta, "online": {**c, "reminded": True}}
            msgs = []
            for sid in todo:
                stu = await s.get(Student, sid)
                for tgt in dict.fromkeys(await S.parent_tg_ids(s, sid)):
                    msgs.append((tgt, f"⏰ {stu.full_name}: «{t.topic[:40]}» onlayn testi {end:%d.%m %H:%M} da yopiladi. "
                                      "Hali topshirilmagan."))
            await s.commit()
            for tgt, text in msgs:
                await send(bot, tgt, text)


def register(sch, bot) -> None:
    sch.add_job(finalize_job, "cron", minute="*/5", args=[bot])
    sch.add_job(remind_job, "cron", minute="*/15", args=[bot])


async def _notify_results(bot, tid: int) -> None:
    """Test yopilgach har bir topshirgan o'quvchining ota-onasi/o'zi: ball + kuchli/zaif mavzular + tahlilga havola."""
    from aiogram.types import InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, WebAppInfo
    from app.bot.notify import send
    from app.family_api import family_url
    base = family_url()
    kb = IM(inline_keyboard=[[IB(text="📖 Xatolar tahlili", web_app=WebAppInfo(url=f"{base}?tab=test"))]]) if base else None
    msgs = []
    async with Session() as s:
        t = await s.get(Test, tid)
        for p in (await s.execute(select(TestPaper).where(TestPaper.test_id == tid))).scalars():
            if not p.answers or p.absent or p.via not in ("online", "missed"):
                continue
            e = await s.get(Enrollment, p.enrollment_id)
            stu = await s.get(Student, e.student_id)
            tp = await paper_topics(s, p)
            n = len(p.key)
            if p.via == "missed":
                text = (f"🌐 <b>Onlayn test yopildi</b> · {t.topic[:50]}\n⛔ {stu.full_name} testni muddatida topshirmadi — "
                        "natija <b>0</b> ball. Sabab bo'lsa, ustozga xabar bering.")
                for tgt in dict.fromkeys(await S.parent_tg_ids(s, stu.id)):
                    msgs.append((tgt, text, False))
                continue
            text = (f"🌐 <b>Onlayn test yopildi</b> · {t.topic[:50]}\n{stu.full_name}: <b>{p.correct} / {n}</b> "
                    f"({round(100 * p.correct / n)}%)")
            if tp["strong"]:
                text += "\n💪 Kuchli: " + ", ".join(tp["strong"][:4])
            if tp["weak"]:
                text += "\n🎯 Takrorlash kerak: " + ", ".join(tp["weak"][:4])
            for tgt in dict.fromkeys(await S.parent_tg_ids(s, stu.id)):
                msgs.append((tgt, text, True))
    for tgt, text, with_kb in msgs:
        await send(bot, tgt, text, **({"reply_markup": kb} if with_kb else {}))
