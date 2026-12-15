"""Testlar Mini App'da — botdagi «📝 Nazoratlar» → testlar bilan bir xil ishlar, bir xil xizmatlar (`tests_flow`):
so'rov yuborish (rasm/PDF bilan), rahbar test faylini yuklashi, ko'rib chiqish/tasdiq/qaytarish, so'rovni bekor qilish,
natijalarni qo'lda kiritish va yakunlash.

POST /o/api/st/t/list     — {init}: mening guruhlarim, testlar (holati + tugmalar), kutayotgan so'rovlar (rahbar)
POST /o/api/st/t/roster   — {init, gid, eid?}: shu nazoratga ochiq nazoratlar va o'quvchilar (kimga test bor)
POST /o/api/st/t/request  — {init, gid, eid?, students?, topic, n, tokens[], planned?}: test so'rash (`request_test`)
POST /o/api/st/t/upload   — {init, tid | gid+eid+students, text}: test faylini (.txt matni) yuklash (`ingest_test_file`)
POST /o/api/st/t/review   — {init, tid}: ko'rib chiqish uchun savollar (to'g'ri javob bilan)
POST /o/api/st/t/approve  — {init, tid} · /t/return — {init, tid, note} · /t/cancel — {init, tid}
                            (so'rovni yoki tasdiqlangan nazoratni bekor qilish — `cancel_exam_tests`)
POST /o/api/st/t/papers   — {init, tid}: o'quvchilar varaqlari holati (natija kiritish uchun)
POST /o/api/st/t/ans      — {init, pid, text}: bitta o'quvchi javoblari (`enter_manual_answers` + `store_paper_answers`)
POST /o/api/st/t/absent   — {init, pid}: qatnashmadi · /t/finish — {init, tid, force?, skip?}: natijalarni yakunlash
"""
from __future__ import annotations

import re
from datetime import date

from fractions import Fraction

from aiohttp import web
from sqlalchemy import select

from app import online_api as OA
from app import services as S
from app import test_online as TO
from app import upload_api as UP
from app.bot import tests_flow as TF
from app.db.models import Enrollment, Exam, Group, Student, Test, TestPaper, TestQuestion
from app.logic import mathtext as M
from app.staff_api import role_of

WHO = ("oqituvchi", "yordamchi", "rahbar")


async def _me(req: web.Request):
    d, tg = await OA._cab_user(req)
    if not tg:
        return d, 0, None, OA._err("Telegram orqali oching", 403)
    async with OA.Session() as s:
        st = (await S.who_by_tg(s, tg)).staff
        role = role_of(st) if st else None
    if not st or role not in WHO:
        return d, tg, None, OA._err("Bu bo'lim o'qituvchi, yordamchi va rahbar uchun", 403)
    return d, tg, role, None


def _plain(text: str) -> str:
    return re.sub(r"</?(b|i|code|u)>", "", text or "")


def _ok(**kw) -> web.Response:
    return web.json_response({"ok": True, **kw}, headers={"Cache-Control": "no-store"})


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


async def tlist(req: web.Request) -> web.Response:
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    boss = role == "rahbar"
    async with OA.Session() as s:
        st = await TF._staff(s, tg)
        groups = [{"g": g.id, "name": g.name} for g in await TF._groups_for(s, st)]
        q = select(Test, Group.name).join(Group, Group.id == Test.group_id).where(Group.active).order_by(Test.id.desc()).limit(30)
        if not boss:
            q = q.where(Test.group_id.in_([g["g"] for g in groups] or [0]))
        rows = (await s.execute(q)).all()
        out = []
        for t, gname in rows:
            ps = list((await s.execute(select(TestPaper).where(TestPaper.test_id == t.id))).scalars())
            ex = await s.get(Exam, t.exam_id) if t.exam_id else None
            fin = bool(ex and ex.status == "otdi")
            can_review = t.status == "korib" and await TF._can_review(s, st, t)
            out.append({"id": t.id, "group": gname, "topic": (t.topic or "")[:80], "status": t.status,
                        "status_t": TF.ST.get(t.status, t.status), "n": t.n_questions,
                        "scope": "butun guruh" if t.students is None else f"{len(t.students)} o'quvchi",
                        "when": TF._exam_label(ex) if ex else ((t.meta or {}).get("sana") or ""),
                        "note": t.review_note if t.status == "qaytarildi" else "",
                        "files": len(t.photos or []),
                        "can_upload": boss and t.status in ("sorov", "qaytarildi"),
                        "can_cancel": t.status in ("sorov", "qaytarildi") and (boss or t.requested_by == st.id),
                        "can_drop": (t.status == "tasdiq" and not fin
                                     and (boss or t.requested_by == st.id or await _is_teacher(s, st, t))),
                        "can_review": can_review,
                        "can_edit": bool(t.status == "korib" or (t.status == "tasdiq" and (t.meta or {}).get("mode") == "online"
                                                                  and not t.printed_at)) and await TF._can_review(s, st, t),
                        "papers": {"done": sum(1 for p in ps if p.answers or p.absent), "total": len(ps)} if ps else None,
                        "finished": fin, "done": _is_done(t, ex), "mode": (t.meta or {}).get("mode") or "qogoz",
                        "on": (await TO.progress(s, t)) if t.status == "tasdiq" and (t.meta or {}).get("mode") == "online" else None})
    return _ok(role=role, groups=groups, tests=out)


async def roster(req: web.Request) -> web.Response:
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    gid, eid = _int(d.get("gid")), _int(d.get("eid"))
    async with OA.Session() as s:
        st = await TF._staff(s, tg)
        if gid not in {g.id for g in await TF._groups_for(s, st)}:
            return OA._err("Bu guruh sizniki emas", 403)
        exams = [{"eid": e.id, "label": TF._exam_label(e), "taken": k, "total": n} for e, k, n in await TF._open_exams(s, gid)]
        ex = await s.get(Exam, eid) if eid else None
        if ex and ex.group_id != gid:
            return OA._err("Nazorat topilmadi", 404)
        enrs = await TF._exam_roster(s, ex, gid)
        whole, taken = await TF._taken(s, eid) if eid else (False, set())
        students = [{"id": e.id, "name": e.student.full_name, "taken": e.id in taken} for e in enrs]
    return _ok(exams=exams, students=students, whole=whole)


async def request(req: web.Request) -> web.Response:
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    gid, n = _int(d.get("gid")), _int(d.get("n"))
    if gid is None or n is None:
        return OA._err("So'rov to'liq emas", 400)
    files, taken_tokens = [], []
    for tok in (d.get("tokens") or [])[:12]:
        got = UP.take(tg, str(tok))
        if not got:
            for fid, uid, tk in taken_tokens:          # xato — olingan tokenlarni qaytaramiz
                UP.give_back(tg, tk, fid, uid)
            return OA._err("Fayl eskirgan. Qaytadan yuklang.", 410)
        files.append(got[0])
        taken_tokens.append((got[0], got[1], str(tok)))
    students = d.get("students")
    planned = None
    if d.get("planned") and not _int(d.get("eid")):
        try:
            planned = date.fromisoformat(str(d["planned"])[:10]).isoformat()
        except ValueError:
            return OA._err("Sana noto'g'ri", 400)
    r = await TF.request_test(req.app["bot"], tg, gid, _int(d.get("eid")) or None,
                              None if students is None else [_int(x) for x in students], str(d.get("topic") or ""), n,
                              files, planned, d.get("fmt") if d.get("fmt") in ("online", "qogoz") else None)
    if r.get("err"):
        for fid, uid, tk in taken_tokens:
            UP.give_back(tg, tk, fid, uid)
        return OA._err(r["err"], 409)
    return _ok(tid=r["tid"], left=r["left"])


async def upload(req: web.Request) -> web.Response:
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    text = str(d.get("text") or "")
    if len(text) < 20 or len(text) > 600_000:
        return OA._err("Fayl bo'sh yoki juda katta", 400)
    students = d.get("students")
    data = {"tid": _int(d.get("tid")), "gid": _int(d.get("gid")), "eid": _int(d.get("eid")) or None,
            "students": None if students is None else [_int(x) for x in students], "planned": d.get("planned") or None}
    r = await TF.ingest_test_file(req.app["bot"], tg, text, data, tg)
    if r.get("errors"):
        return web.json_response({"ok": False, "error": "Faylda xatolar bor", "errors": r["errors"][:20]})
    if r.get("err"):
        return OA._err(r["err"], 409)
    return _ok(tid=r["tid"], summary=_plain(r["summary"]), own=r["own"], names=r["names"], n_review=r["n_review"])


async def review(req: web.Request) -> web.Response:
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    tid = _int(d.get("tid"))
    async with OA.Session() as s:
        t = await s.get(Test, tid) if tid else None
        st = await TF._staff(s, tg)
        if not t or not await TF._can_review(s, st, t):
            return OA._err("Test topilmadi", 404)
        qs = (await s.execute(select(TestQuestion).where(TestQuestion.test_id == t.id)
                              .order_by(TestQuestion.variant, TestQuestion.qid).limit(400))).scalars().all()
        g = await s.get(Group, t.group_id)
        items = [{"qid": q.qid, "v": q.variant, "level": q.level, "text": q.text, "options": q.options, "answer": q.answer,
                  "fig": bool(q.figure)} for q in qs]
        can_edit = bool(t.status == "korib" or (t.status == "tasdiq" and (t.meta or {}).get("mode") == "online" and not t.printed_at))
    return _ok(id=t.id, group=g.name, topic=t.topic, version=t.version, status=t.status, questions=items,
               want=(t.meta or {}).get("want") or "", can_edit=can_edit, online=(t.meta or {}).get("mode") == "online")


async def qfix(req: web.Request) -> web.Response:
    """{tid, qid, text?, options?[4], answer?} — savolni tahrirlash."""
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    opts = d.get("options")
    r = await TF.fix_question(tg, _int(d.get("tid")) or 0, _int(d.get("qid")) or 0,
                              str(d["text"]) if d.get("text") is not None else None,
                              opts if isinstance(opts, list) else None,
                              str(d["answer"]).upper() if d.get("answer") is not None else None)
    return _ok(papers=r["papers"]) if r.get("ok") else OA._err(r["err"], 409)


async def approve(req: web.Request) -> web.Response:
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    r = await TF.approve_test(req.app["bot"], tg, _int(d.get("tid")) or 0, online=bool(d.get("online")))
    return _ok() if not r.get("err") else OA._err(r["err"], 409)


async def tret(req: web.Request) -> web.Response:
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    r = await TF.return_test(req.app["bot"], tg, _int(d.get("tid")) or 0, str(d.get("note") or ""))
    return _ok() if not r.get("err") else OA._err(r["err"], 409)


async def cancel(req: web.Request) -> web.Response:
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    tid = _int(d.get("tid")) or 0
    async with OA.Session() as s:
        t = await s.get(Test, tid) if tid else None
        approved = bool(t and t.status == "tasdiq")
    if approved:                                   # tasdiqlangan nazorat (varaqlar tayyor) — butunlay bekor qilinadi
        r = await TF.cancel_exam_tests(req.app["bot"], tg, tid)
    else:
        r = await TF.cancel_test_request(req.app["bot"], tg, tid)
    return _ok() if not r.get("err") else OA._err(r["err"], 409)


async def _is_teacher(s, st, t) -> bool:
    g = await s.get(Group, t.group_id)
    return bool(g and g.teacher_id == st.id)


async def papers(req: web.Request) -> web.Response:
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    tid = _int(d.get("tid"))
    async with OA.Session() as s:
        t = await s.get(Test, tid) if tid else None
        st = await TF._staff(s, tg)
        if not t or not await TF._can_review(s, st, t):
            return OA._err("Test topilmadi", 404)
        ts = await TF.scope_tests(s, tid)
        ps = await TF.scope_papers(s, tid)
        names = {}
        for p in ps:
            e = await s.get(Enrollment, p.enrollment_id)
            stu = await s.get(Student, e.student_id) if e else None
            names[p.id] = stu.full_name if stu else "?"
        ps.sort(key=lambda p: names[p.id])
        ex = await s.get(Exam, t.exam_id) if t.exam_id else None
        items = [{"pid": p.id, "name": names[p.id], "code": p.code, "n": len(p.key or ""), "answers": p.answers or "",
                  "absent": p.absent, "correct": p.correct, "unsure": len(TF._uns(p))} for p in ps]
        with_papers = {p.test_id for p in ps}
        not_ready = [f"#{x.id} {x.topic[:30]}" for x in ts if x.id not in with_papers]
    return _ok(tid=tid, topic=t.topic, items=items, finished=bool(ex and ex.status == "otdi"), not_ready=not_ready)


async def ans(req: web.Request) -> web.Response:
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    pid = _int(d.get("pid"))
    r = await TF.enter_manual_answers(tg, pid or 0, str(d.get("text") or ""))
    if r.get("err"):
        return OA._err(r["err"], 400)
    res = await TF.store_paper_answers(tg, pid, r["answers"], r["scanned"], r["unsure"])
    return _ok(name=res["name"], correct=res["correct"], n=res["n"], answers=res["answers"], dbl=res["dbl"])


async def absent(req: web.Request) -> web.Response:
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    r = await TF.mark_absent(tg, _int(d.get("pid")) or 0)
    return _ok() if not r.get("err") else OA._err(r["err"], 403)


async def finish(req: web.Request) -> web.Response:
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    r = await TF.finish_exam(req.app["bot"], tg, _int(d.get("tid")) or 0, bool(d.get("force")), bool(d.get("skip")))
    if r.get("err"):
        return OA._err(r["err"], 403)
    if r.get("warn"):
        return web.json_response({"ok": True, "warn": r["warn"], "n": r.get("n"), "text": r.get("text")})
    return _ok(sent=r["sent"])


async def online_open(req: web.Request) -> web.Response:
    """{tid, minutes, close: 'YYYY-MM-DDTHH:MM'} — testni onlayn ochish / muddatni uzaytirish."""
    from datetime import datetime
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    try:
        close = datetime.fromisoformat(str(d.get("close") or ""))
    except ValueError:
        return OA._err("Yopilish vaqti noto'g'ri", 400)
    r = await TO.open_online(req.app["bot"], tg, _int(d.get("tid")) or 0, d.get("minutes"), close)
    return _ok(n=r["n"], sent=r["sent"], unreached=r.get("unreached", [])) if r.get("ok") else OA._err(r["err"], 409)


async def _on_summary(t: Test) -> dict | None:
    if not TO.cfg(t):
        return None
    async with OA.Session() as s:
        R = (await TO.results(s, t))["sum"]
    return {**R, "avg_dur": TO.fmt_dur(R["avg_secs"]), "min_dur": TO.fmt_dur(R["min_secs"]), "max_dur": TO.fmt_dur(R["max_secs"])}


async def online_stat(req: web.Request) -> web.Response:
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    async with OA.Session() as s:
        t = await s.get(Test, _int(d.get("tid")) or 0)
        if not t or not await TF._can_review(s, await TF._staff(s, tg), t):
            return OA._err("Test topilmadi", 404)
        pr = await TO.progress(s, t)
        at = TO.now()
        rows = []
        for p in (await s.execute(select(TestPaper).where(TestPaper.test_id == t.id))).scalars():
            e = await s.get(Enrollment, p.enrollment_id)
            stu = await s.get(Student, e.student_id)
            stt = TO.state_of(t, p, at) if TO.cfg(t) else "new"
            sec = TO.spent_seconds(t, p) if stt == "done" else None
            row = {"pid": p.id, "sid": stu.id, "reach": await TO.reachable(s, stu.id), "name": stu.full_name, "state": stt,
                   "correct": p.correct, "n": len(p.key), "leaves": p.leaves or 0,
                   "pct": float(round(Fraction(100 * (p.correct or 0), len(p.key)), 1)) if stt == "done" and p.key else None,
                   "secs": sec, "dur": TO.fmt_dur(sec), "auto": bool(sec is not None and TO.timed_out(t, p)),
                   "start": f"{p.started_at:%H:%M}" if p.started_at else None,
                   "end": f"{p.submitted_at:%H:%M}" if p.submitted_at and stt == "done" else None}
            if p.answers and not p.absent:
                tp = await TO.paper_topics(s, p)
                row["strong"], row["weak"] = tp["strong"][:3], tp["weak"][:3]
            rows.append(row)
        gt = await TO.group_topics(s, t)
        cands = await TO.candidates(s, t)
    if TO.cfg(t) and not pr["open"]:             # yopilgan test: natija bo'yicha (foiz kamayish, teng bo'lsa tezroq)
        rows.sort(key=lambda r: (r["state"] != "done", -(r["pct"] or 0), r["secs"] if r["secs"] is not None else 10**9, r["name"]))
    else:
        rows.sort(key=lambda r: r["name"])
    R = await _on_summary(t)
    return _ok(**pr, summary=R, mode=(t.meta or {}).get("mode") or "qogoz", rows=rows, cands=cands, topic=t.topic, topics=gt["rows"], gweak=gt["weak"], gstrong=gt["strong"])


async def online_close(req: web.Request) -> web.Response:
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    r = await TO.close_now(req.app["bot"], tg, _int(d.get("tid")) or 0)
    return _ok() if r.get("ok") else OA._err(r["err"], 409)


async def online_reset(req: web.Request) -> web.Response:
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    r = await TO.reset_attempt(tg, _int(d.get("pid")) or 0)
    return _ok() if r.get("ok") else OA._err(r["err"], 409)


async def online_add(req: web.Request) -> web.Response:
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    r = await TO.add_student(req.app["bot"], tg, _int(d.get("tid")) or 0, _int(d.get("eid")) or 0)
    return _ok(name=r["name"], sent=r["sent"], unreached=r["unreached"], open=r["open"]) if r.get("ok") else OA._err(r["err"], 409)


# ---------- Hisobot: tugagan onlayn va oflayn testlar (faqat rahbar) ----------
def _is_done(t: Test, ex: Exam | None) -> bool:
    """Tugagan test: nazorat yakunlangan yoki onlayn test yopilgan (muddati o'tgan / yopilgan)."""
    if ex and ex.status == "otdi":
        return True
    return bool((t.meta or {}).get("mode") == "online" and TO.cfg(t) and not TO.is_open(t))


async def _paper_rows(s, t: Test) -> list[dict]:
    rows = []
    for p, e in (await s.execute(select(TestPaper, Enrollment).join(Enrollment, Enrollment.id == TestPaper.enrollment_id)
                                 .where(TestPaper.test_id == t.id))).all():
        stu = await s.get(Student, e.student_id)
        n = len(p.qids or [])
        if p.absent:
            stt = "Kelmadi"
        elif p.via == "missed":
            stt = "Kirmadi (0)"
        elif p.answers:
            stt = "Topshirdi"
        else:
            stt = "Topshirmadi"
        done = bool(p.answers) and not p.absent
        c = p.correct if p.correct is not None else (0 if p.via == "missed" else None)
        sec = TO.spent_seconds(t, p) if done else None
        rows.append({"name": stu.full_name, "state": stt, "correct": c, "n": n,
                     "pct": round(100 * c / n) if (c is not None and n and (done or p.via == "missed")) else None,
                     "secs": sec, "dur": TO.fmt_dur(sec) if sec is not None else ""})
    rows.sort(key=lambda r: (-(r["pct"] if r["pct"] is not None else -1), r["name"]))
    return rows


async def rep_list(req: web.Request) -> web.Response:
    """Tugagan testlar hisoboti: {mode?: online|qogoz, month?: 'YYYY-MM'}. Faqat rahbar."""
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    if role != "rahbar":
        return OA._err("Hisobot faqat rahbar uchun", 403)
    mode, month = str(d.get("mode") or ""), str(d.get("month") or "")
    async with OA.Session() as s:
        q = (select(Test, Group.name).join(Group, Group.id == Test.group_id).where(Test.status == "tasdiq")
             .order_by(Test.id.desc()).limit(300))
        out, months = [], set()
        for t, gname in (await s.execute(q)).all():
            m = (t.meta or {}).get("mode") or "qogoz"
            ex = await s.get(Exam, t.exam_id) if t.exam_id else None
            if not _is_done(t, ex):
                continue
            ym = f"{t.created_at:%Y-%m}" if t.created_at else ""
            months.add(ym)
            if (mode and m != mode) or (month and ym != month):
                continue
            rows = await _paper_rows(s, t)
            pcts = [r["pct"] for r in rows if r["pct"] is not None]
            out.append({"id": t.id, "group": gname, "topic": (t.topic or "")[:80], "mode": m, "date": f"{t.created_at:%d.%m.%Y}" if t.created_at else "",
                        "n": t.n_questions, "total": len(rows), "done": sum(1 for r in rows if r["state"] == "Topshirdi"),
                        "missed": sum(1 for r in rows if r["state"] in ("Kirmadi (0)", "Topshirmadi")),
                        "absent": sum(1 for r in rows if r["state"] == "Kelmadi"),
                        "avg": round(sum(pcts) / len(pcts)) if pcts else None})
    return _ok(items=out, months=sorted(months, reverse=True))


async def rep_one(req: web.Request) -> web.Response:
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    if role != "rahbar":
        return OA._err("Hisobot faqat rahbar uchun", 403)
    async with OA.Session() as s:
        t = await s.get(Test, _int(d.get("tid")) or 0)
        if not t:
            return OA._err("Test topilmadi", 404)
        return _ok(rows=await _paper_rows(s, t))


async def rep_xlsx(req: web.Request) -> web.Response:
    """Hisobotni Excel fayl qilib botga (rahbarning shaxsiy chatiga) yuboradi."""
    import io
    from aiogram.types import BufferedInputFile
    from openpyxl import Workbook
    from openpyxl.styles import Font
    r = await rep_list(req)
    body = r.text if hasattr(r, "text") else ""
    import json
    data = json.loads(body)
    if not data.get("ok"):
        return r
    d, tg, role, _ = await _me(req)
    wb = Workbook()
    ws = wb.active
    ws.title = "Testlar"
    ws.append(["№", "Sana", "Guruh", "Mavzu", "Turi", "Savollar", "O'quvchi", "Topshirdi", "Kirmadi/0", "Kelmadi", "O'rtacha %"])
    for x in data["items"]:
        ws.append([x["id"], x["date"], x["group"], x["topic"], "Onlayn" if x["mode"] == "online" else "Oflayn", x["n"],
                   x["total"], x["done"], x["missed"], x["absent"], x["avg"]])
    ws2 = wb.create_sheet("Natijalar")
    ws2.append(["Test №", "Guruh", "Mavzu", "Turi", "O'quvchi", "Holat", "To'g'ri", "Savol", "%", "Vaqt (daqiqa)"])
    async with OA.Session() as s:
        for x in data["items"]:
            t = await s.get(Test, x["id"])
            for row in await _paper_rows(s, t):
                ws2.append([x["id"], x["group"], x["topic"], "Onlayn" if x["mode"] == "online" else "Oflayn", row["name"],
                            row["state"], row["correct"], row["n"], row["pct"],
                            round(row["secs"] / 60, 2) if row.get("secs") is not None else None])
    for w in (ws, ws2):
        for c in w[1]:
            c.font = Font(bold=True)
        for col in w.columns:
            w.column_dimensions[col[0].column_letter].width = min(40, max(10, max(len(str(c.value or "")) for c in col) + 2))
    buf = io.BytesIO()
    wb.save(buf)
    name = f"testlar-hisoboti-{date.today():%Y-%m-%d}.xlsx"
    await req.app["bot"].send_document(tg, BufferedInputFile(buf.getvalue(), filename=name),
                                       caption=f"📊 Testlar hisoboti — {len(data['items'])} ta test")
    return _ok(sent=True, n=len(data["items"]))


# ---------------- o'quvchi javoblari: har savol bo'yicha to'g'ri/xato; savollar tahlili ----------------
def _opt_text(q, perm, letter: str) -> str:
    """Varaqdagi harfga (A–D) mos variant matni: varaqda javoblar aralashtirilgan, perm[j] — asl variant indeksi."""
    try:
        return M.plain(str(q.options[perm["ABCD".index(letter)]]))[:120]
    except Exception:
        return ""


def _qmap(qs, variant: str | None) -> dict:
    out: dict = {}
    for q in qs:
        if q.qid not in out or q.variant == variant:
            out[q.qid] = q
    return out


async def pcard(req: web.Request) -> web.Response:
    """{pid}: bitta o'quvchining varag'i — har savolda uning javobi, to'g'ri javob, to'g'ri/xato, mavzu; mavzu bo'yicha xulosa."""
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    pid = _int(d.get("pid"))
    async with OA.Session() as s:
        p = await s.get(TestPaper, pid) if pid else None
        t = await s.get(Test, p.test_id) if p else None
        st = await TF._staff(s, tg)
        if not t or not await TF._can_review(s, st, t):
            return OA._err("Varaq topilmadi", 404)
        e = await s.get(Enrollment, p.enrollment_id)
        stu = await s.get(Student, e.student_id)
        g = await s.get(Group, t.group_id)
        qs = _qmap((await s.execute(select(TestQuestion).where(TestQuestion.test_id == t.id))).scalars().all(), p.variant)
        sec = TO.spent_seconds(t, p) if (t.meta or {}).get("mode") == "online" and TO.cfg(t) else None
    n = len(p.key or "")
    if p.absent or not p.answers:
        return _ok(name=stu.full_name, group=g.name, topic=t.topic, n=n, absent=bool(p.absent), entered=False, items=[])
    items, topics = [], {}
    ok = wrong = blank = dbl = 0
    for i, (a, k) in enumerate(zip(p.answers, p.key)):
        q = qs.get(p.qids[i]) if i < len(p.qids or []) else None
        perm = (p.perms or [None] * n)[i] if i < len(p.perms or []) else None
        good = a == k
        state = "ok" if good else "dbl" if a == "*" else "wrong" if a in "ABCD" else "blank"
        ok += good
        wrong += state == "wrong"
        blank += state == "blank"
        dbl += state == "dbl"
        tp = (q.topic if q and q.topic else "—")
        c = topics.setdefault(tp, [0, 0])
        c[1] += 1
        c[0] += good
        items.append({"i": i + 1, "q": M.plain(q.text)[:260] if q else "", "topic": q.topic if q else None, "level": q.level if q else None,
                      "fig": bool(q and q.figure), "state": state, "mine": a if a in "ABCD" else "", "key": k,
                      "mine_text": _opt_text(q, perm, a) if (q and perm and a in "ABCD") else "",
                      "key_text": _opt_text(q, perm, k) if (q and perm) else ""})
    rows = sorted(({"name": k, "ok": v[0], "n": v[1], "pct": float(round(Fraction(100 * v[0], v[1]), 1))} for k, v in topics.items()),
                  key=lambda r: (r["pct"], r["name"]))
    return _ok(name=stu.full_name, group=g.name, topic=t.topic, n=n, entered=True, absent=False, correct=ok, wrong=wrong, blank=blank,
               double=dbl, pct=float(round(Fraction(100 * ok, n), 1)) if n else None, variant=p.variant, code=p.code,
               secs=sec, dur=TO.fmt_dur(sec) if sec is not None else None, topics=rows, items=items)


async def qstat(req: web.Request) -> web.Response:
    """{tid}: savollar tahlili — har savolni necha foiz to'g'ri yechgan (qiyinidan boshlab), eng ko'p tanlangan xato javob."""
    d, tg, role, err = await _me(req)
    if err is not None:
        return err
    tid = _int(d.get("tid"))
    async with OA.Session() as s:
        t = await s.get(Test, tid) if tid else None
        st = await TF._staff(s, tg)
        if not t or not await TF._can_review(s, st, t):
            return OA._err("Test topilmadi", 404)
        ts = await TF.scope_tests(s, tid)
        ps = [p for p in await TF.scope_papers(s, tid) if p.answers and not p.absent]
        qs = {(q.test_id, q.qid): q for q in (await s.execute(
            select(TestQuestion).where(TestQuestion.test_id.in_([x.id for x in ts] or [0])))).scalars()}
    stat: dict = {}
    for p in ps:
        for i, (a, k) in enumerate(zip(p.answers, p.key)):
            if i >= len(p.qids or []):
                break
            q = qs.get((p.test_id, p.qids[i]))
            c = stat.setdefault((p.test_id, p.qids[i]), {"n": 0, "ok": 0, "wrong": {}, "blank": 0})
            c["n"] += 1
            if a == k:
                c["ok"] += 1
            elif a in "ABCD" and q is not None and i < len(p.perms or []):
                w = p.perms[i]["ABCD".index(a)]
                c["wrong"][w] = c["wrong"].get(w, 0) + 1
            else:
                c["blank"] += 1
    out = []
    for key, c in stat.items():
        q = qs.get(key)
        top = max(c["wrong"].items(), key=lambda kv: kv[1]) if c["wrong"] else None
        out.append({"qid": key[1], "q": M.plain(q.text)[:200] if q else "", "topic": q.topic if q else None, "level": q.level if q else None,
                    "n": c["n"], "ok": c["ok"], "pct": float(round(Fraction(100 * c["ok"], c["n"]), 1)), "blank": c["blank"],
                    "top_wrong": (M.plain(str(q.options[top[0]]))[:80] if q else "") if top else None,
                    "top_wrong_n": top[1] if top else 0})
    out.sort(key=lambda r: (r["pct"], r["qid"]))
    allc = sum(x["ok"] for x in out)
    alln = sum(x["n"] for x in out)
    return _ok(topic=t.topic, students=len(ps), items=out, avg=float(round(Fraction(100 * allc, alln), 1)) if alln else None)


def add_routes(app: web.Application) -> None:
    for path, fn in (("list", tlist), ("roster", roster), ("request", request), ("upload", upload), ("review", review), ("qfix", qfix),
                     ("approve", approve), ("return", tret), ("cancel", cancel), ("papers", papers), ("ans", ans),
                     ("absent", absent), ("finish", finish), ("online", online_open), ("onstat", online_stat),
                     ("onclose", online_close), ("onreset", online_reset), ("onadd", online_add),
                     ("rep", rep_list), ("repone", rep_one), ("repx", rep_xlsx), ("pcard", pcard), ("qstat", qstat)):
        app.router.add_post(f"/o/api/st/t/{path}", fn)
