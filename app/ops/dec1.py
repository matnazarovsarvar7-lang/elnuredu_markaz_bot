"""Bir martalik ma'lumot ishlari (serverda, qo'lda ishga tushiriladi). Standart — FAQAT KO'RISH (hech narsa yozilmaydi);
haqiqatan bajarish uchun oxiriga --apply qo'shing.

  docker compose exec bot python -m app.ops.dec1 fizika [--from "NOM"] [--to "NOM"] [--apply]
  docker compose exec bot python -m app.ops.dec1 chiqar "Familiya Ism" [--apply]
  docker compose exec bot python -m app.ops.dec1 sinov [--guruh "NOM"]... [--oquvchi "ISM"]... [--apply]
  docker compose exec bot python -m app.ops.dec1 tarix [--oldin 2026-12-01] [--apply]
  docker compose exec bot python -m app.ops.dec1 qarz fayl.csv [--month 2026-11] [--unit 1000] [--apply]

qarz fayli: har qatorda «Familiya Ism;summa». Mos kelmagan yoki aniq bo'lmagan o'quvchi YOZILMAYDI — ro'yxatda ko'rsatiladi.
Telefon raqami chiqarilmaydi."""
from __future__ import annotations

import argparse
import asyncio
import csv
from datetime import date, datetime
from difflib import SequenceMatcher

from sqlalchemy import delete, func, select

from app import services as S
from app.db.models import (Achievement, AuditLog, Attendance, Base, Certificate, CoinTx, Enrollment, Exam, Freeze, Group,
                           Lesson, Moc, Murojaat, Order, Payment, Setting, StaffLeave, StaffPoint, Student, SurveyAnswer, Test)
from app.db.session import Session

OLD_DEBT_BATCH = "eski-qarz"


# ------------------------------------------------------------------ fizika toq -> juft
async def fizika(s, name_from: str | None, name_to: str | None, apply: bool, today: date | None = None) -> list[str]:
    today = today or date.today()
    log: list[str] = []
    gs = list((await s.execute(select(Group).where(Group.active).order_by(Group.name))).scalars())
    if name_from and name_to:
        src = next((g for g in gs if g.name == name_from), None)
        dst = next((g for g in gs if g.name == name_to), None)
    else:
        phys = [g for g in gs if "fizika" in (g.name or "").lower() or "fizika" in (g.subject or "").lower()]
        toq = [g for g in phys if g.days == "toq"]
        juft = [g for g in phys if g.days == "juft"]
        if len(toq) != 1 or len(juft) != 1:
            return ["❓ Fizika guruhlari aniq emas. Topilgan: " + ", ".join(f"«{g.name}» ({g.days})" for g in phys) +
                    '\n   Aniq ko\'rsating: --from "TOQ GURUH NOMI" --to "JUFT GURUH NOMI"']
        src, dst = toq[0], juft[0]
    if not src or not dst or src.id == dst.id:
        return ["❓ Guruh nomi topilmadi (faol guruhlar: " + ", ".join(g.name for g in gs) + ")"]
    log.append(f"Ko'chiriladi: «{src.name}» ({src.days}) → «{dst.name}» ({dst.days}). To'lov miqdorlari, chegirma va to'lov tarixi o'zgarmaydi.")
    enrs = list((await s.execute(select(Enrollment).where(Enrollment.group_id == src.id, Enrollment.active))).scalars())
    have = set((await s.execute(select(Enrollment.student_id).where(Enrollment.group_id == dst.id, Enrollment.active))).scalars())
    moved = skipped = 0
    for e in enrs:
        stu = await s.get(Student, e.student_id)
        if e.student_id in have:
            log.append(f"  ⚠️ {stu.full_name} juft guruhda allaqachon bor — toq yozuvi yopiladi (qo'shilmaydi).")
            if apply:
                e.active, e.left_date = False, today
            skipped += 1
            continue
        log.append(f"  ✅ {stu.full_name}")
        if apply:
            e.group_id = dst.id
        moved += 1
    fut = list((await s.execute(select(Exam).where(Exam.group_id == src.id, Exam.status == "reja", Exam.date >= today))).scalars())
    log.append(f"Ko'chdi: {moved}, takror: {skipped}. Kelasi rejalashtirilgan nazoratlar bekor qilinadi: {len(fut)}.")
    if apply:
        for x in fut:
            x.status, x.moved_note = "bekor", "Guruh yopildi (juft kunga ko'chirildi)"
        empty = (await s.execute(select(Lesson).where(Lesson.group_id == src.id, Lesson.date > today, Lesson.confirmed_at.is_(None)))).scalars().all()
        for les in empty:
            has = (await s.execute(select(Attendance.id).where(Attendance.lesson_id == les.id))).first()
            if not has:
                await s.delete(les)
        src.active = False
        src.name = f"{src.name} (arxiv)"      # nomi bo'shaydi; tarix (davomat, nazorat) saqlanadi
        await s.commit()
        log.append(f"«{src.name}» guruhi o'chirildi (arxivga olindi: tarixi saqlanadi, ro'yxatlarda ko'rinmaydi).")
    return log


# ------------------------------------------------------------------ o'quvchini botdan chiqarish
async def find_students(s, query: str, ratio: float = 0.0) -> list[tuple[Student, float]]:
    key = S.name_key(query)
    out = []
    for st in (await s.execute(select(Student))).scalars():
        k = S.name_key(st.full_name)
        r = 1.0 if k == key else SequenceMatcher(None, k, key).ratio()
        if r >= ratio:
            out.append((st, r))
    out.sort(key=lambda x: -x[1])
    return out


async def chiqar(s, query: str, apply: bool, today: date | None = None) -> list[str]:
    today = today or date.today()
    found = [x for x in await find_students(s, query, 0.8)]
    if not found:
        return [f"❌ «{query}» botda topilmadi."]
    if len(found) > 1 and found[0][1] < 1.0 or len([x for x in found if x[1] == 1.0]) > 1:
        return [f"❓ «{query}» uchun bir nechta o'xshash: " + ", ".join(f"{x.full_name} ({r:.0%})" for x, r in found[:5]) +
                ". Aniq to'liq ismini yozing."]
    st = found[0][0]
    enrs = list((await s.execute(select(Enrollment).where(Enrollment.student_id == st.id, Enrollment.active))).scalars())
    log = [f"{st.full_name}: {len(enrs)} ta faol guruhdan chiqariladi, holati «ketgan» bo'ladi. O'quvchi ma'lumoti bazada SAQLANADI (reklama uchun)."]
    if apply:
        for e in enrs:
            e.active, e.left_date = False, today
        st.status = "ketgan"
        await s.commit()
    return log


# ------------------------------------------------------------------ sinov guruh va sinov o'quvchilarni butunlay o'chirish
SINOV_WORDS = ("sinov", "test", "demo", "namuna", "sinash", "тест")


def _is_sinov_name(name: str | None) -> bool:
    n = (name or "").lower()
    return any(w in n for w in SINOV_WORDS)


async def _cascade(s, table, ids: list, apply: bool, counts: dict) -> None:
    """`table` dagi `ids` qatorlari va ularga bog'langan HAMMA qatorlar (FK bo'yicha pastga) — sanaydi, apply bo'lsa o'chiradi."""
    if not ids:
        return
    pk = list(table.primary_key.columns)
    for t in Base.metadata.sorted_tables:
        for fk in t.foreign_keys:
            if fk.column.table is not table or fk.column.name != (pk[0].name if len(pk) == 1 else None):
                continue
            tpk = list(t.primary_key.columns)
            if len(tpk) == 1:
                child = [r[0] for r in (await s.execute(select(tpk[0]).where(fk.parent.in_(ids)))).all()]
                await _cascade(s, t, child, apply, counts)
            else:
                n = (await s.execute(select(func.count()).select_from(t).where(fk.parent.in_(ids)))).scalar() or 0
                counts[t.name] = counts.get(t.name, 0) + n
                if apply and n:
                    await s.execute(delete(t).where(fk.parent.in_(ids)))
    counts[table.name] = counts.get(table.name, 0) + len(ids)
    if apply:
        await s.execute(delete(table).where(pk[0].in_(ids)))


async def sinov(s, groups: list[str], students: list[str], apply: bool) -> list[str]:
    """Sinov guruhlari (nomida «sinov/test/demo/namuna» yoki --guruh bilan aytilgan) va ularning o'quvchilari (faqat sinov
    guruhlarida bo'lganlar, nomi sinovga o'xshaganlar yoki --oquvchi bilan aytilganlar) bazadan BUTUNLAY o'chiriladi."""
    gs = [g for g in (await s.execute(select(Group))).scalars()
          if _is_sinov_name(g.name) or _is_sinov_name(g.subject) or g.name in groups]
    gids = {g.id for g in gs}
    log = ["Sinov guruhlari: " + (", ".join(f"«{g.name}»" for g in gs) if gs else "topilmadi")]
    stu_ids: dict[int, str] = {}
    for st in (await s.execute(select(Student))).scalars():
        enrs = list((await s.execute(select(Enrollment.group_id).where(Enrollment.student_id == st.id))).scalars())
        only_test = bool(enrs) and all(g in gids for g in enrs)
        if only_test or _is_sinov_name(st.full_name) or st.full_name in students:
            if enrs and not all(g in gids for g in enrs):
                log.append(f"⚠️ «{st.full_name}» sinovga o'xshaydi, lekin boshqa guruhda ham bor — O'CHIRILMADI (kerak bo'lsa: chiqar).")
                continue
            stu_ids[st.id] = st.full_name
    log.append("Sinov o'quvchilari: " + (", ".join(stu_ids.values()) if stu_ids else "topilmadi"))
    counts: dict[str, int] = {}
    await _cascade(s, Student.__table__, list(stu_ids), apply, counts)
    await _cascade(s, Group.__table__, list(gids), apply, counts)
    if apply:
        await s.commit()
    log.append("O'chiriladigan yozuvlar: " + (", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "yo'q"))
    log.append("Haqiqiy o'quvchilar va guruhlarga tegilmaydi. Ota-ona hisoblari (Parent) saqlanadi.")
    return log


LAUNCH_DATE = date(2026, 12, 1)


async def full_clean(s, apply: bool, cutoff: date = LAUNCH_DATE) -> list[str]:
    """BUTUN eski tarixni tozalash — bitta amal: sinov guruh/o'quvchilari + `cutoff` dan oldingi hamma tarix.
    Qoladi: haqiqiy guruhlar va o'quvchilar (+ ota-onalar, xodimlar, arizalar). Cutoff'dan KEYINGI yozuvlarga tegilmaydi,
    shuning uchun ish boshlangandan keyin qayta ishga tushirish ham xavfsiz."""
    log = ["Fizika toq → juft:"] + await fizika(s, None, None, apply)       # o'quvchilar juft guruhga o'tadi, toq guruh arxivga
    log.append("")
    log += await sinov(s, [], [], apply)
    log.append("")
    log += await tarix(s, cutoff, apply)
    return log


# ------------------------------------------------------------------ tarixni tozalash (guruh va o'quvchilar qoladi)
async def tarix(s, cutoff: date, apply: bool) -> list[str]:
    """`cutoff` dan OLDINGI tarix: darslar+davomat+baho, nazoratlar+natijalar+testlar, murojaatlar, MOC, sertifikat, audit,
    coin, yutuq, so'rovnoma, ball, ta'til, eski muzlatishlar. QOLADI: guruhlar, o'quvchilar, yozilishlar (enrollment), ota-onalar,
    xodimlar, arizalar (reklama bazasi), do'kon/ombor, kutubxona, sozlamalar. Pul yozuvlari (to'lov, kassa, oylik) bu yerda
    tegilmaydi — ularni «🚀 Ishga tushirish» tozalaydi."""
    from datetime import datetime as dt
    cut_dt = dt.combine(cutoff, dt.min.time())
    counts: dict[str, int] = {}
    roots = [
        (Lesson, Lesson.date < cutoff), (Exam, (Exam.date < cutoff) | ((Exam.date == cutoff) & (Exam.status == "reja"))),
        (Test, (Test.created_at < cut_dt) & Test.exam_id.is_(None)),
        (Murojaat, Murojaat.created_at < cut_dt), (Moc, Moc.date < cutoff), (Certificate, Certificate.created_at < cut_dt),
        (AuditLog, AuditLog.created_at < cut_dt), (CoinTx, CoinTx.created_at < cut_dt),
        (Achievement, Achievement.created_at < cut_dt), (SurveyAnswer, SurveyAnswer.created_at < cut_dt),
        (StaffPoint, StaffPoint.date < cutoff), (StaffLeave, StaffLeave.date < cutoff),
        (Order, Order.created_at < cut_dt), (Freeze, Freeze.end < cutoff),
    ]
    for model, cond in roots:
        ids = list((await s.execute(select(model.id).where(cond))).scalars())
        await _cascade(s, model.__table__, ids, apply, counts)
    coins = (await s.execute(select(func.count()).select_from(Student).where(Student.coins != 0))).scalar() or 0
    keep_coin = apply and bool((await s.execute(select(func.count()).select_from(CoinTx).where(CoinTx.created_at >= cut_dt))).scalar())
    log = [f"Tozalash sanasi: {cutoff:%d.%m.%Y} dan oldingi tarix."]
    log += [f"  {k}: {v}" for k, v in sorted(counts.items())] or ["  o'chiriladigan yozuv yo'q"]
    log.append(f"O'quvchilarning coin balansi 0 dan qayta hisoblanadi: {coins} ta o'quvchi.")
    if apply:
        await s.execute(Student.__table__.update().values(coins=0))
        # tozalash sanasidan KEYIN berilgan coinlar (qayta ishga tushirilganda) saqlansin
        for sid, tot in (await s.execute(select(CoinTx.student_id, func.sum(CoinTx.amount)).where(CoinTx.created_at >= cut_dt)
                                         .group_by(CoinTx.student_id))).all():
            await s.execute(Student.__table__.update().where(Student.id == sid).values(coins=max(0, int(tot or 0))))
        y, m = cutoff.year, cutoff.month                       # hisob-kitob cutoff oyidan: eski qarzlar o'chiriladi
        row = await s.get(Setting, "billing_start")
        month = f"{y:04d}-{m:02d}"
        if row:
            row.value = {"month": month}
        else:
            s.add(Setting(key="billing_start", value={"month": month}))
        await s.commit()
        from datetime import timedelta
        from app.bot import exams as EX
        n = await EX.plan_week(EX.monday(cutoff), from_day=cutoff + timedelta(days=1))
        log.append(f"Shu hafta nazorat rejasi ertadan boshlab tuzildi: {n} ta (bugunga nazorat qo'yilmaydi).")
        log.append(f"Hisob-kitob {month} dan boshlanadi (undan oldingi oylar uchun qarz hisoblanmaydi).")
        n = 0
        for e in (await s.execute(select(Enrollment).where(Enrollment.leave_debt_status == "kutilmoqda"))).scalars():
            e.leave_debt_status, n = "kechirildi", n + 1                  # ketganlarning eski qarzi ham o'chiriladi
        await s.commit()
        log.append(f"Ketgan o'quvchilarning eski qarzi o'chirildi: {n} ta.")
    log.append("Guruhlar, o'quvchilar, ota-onalar, xodimlar, arizalar (reklama bazasi) saqlanadi.")
    return log


# ------------------------------------------------------------------ o'tgan oy qarzlari
def parse_debts(path: str, unit: int) -> list[tuple[str, int]]:
    out = []
    with open(path, encoding="utf-8") as f:
        for row in csv.reader(f, delimiter=";"):
            if len(row) >= 2 and row[0].strip() and row[1].strip().replace(" ", "").isdigit():
                out.append((row[0].strip(), int(row[1].replace(" ", "")) * unit))
    return out


async def qarz(s, items: list[tuple[str, int]], month: str, apply: bool) -> list[str]:
    y, m = map(int, month.split("-"))
    log, missing = [], []
    for name, amount in items:
        found = await find_students(s, name, 0.75)
        best = found[0] if found else None
        sure = best and (best[1] == 1.0 or (best[1] >= 0.9 and (len(found) == 1 or found[1][1] < best[1] - 0.05)))
        if not sure:
            missing.append((name, amount, found[:3]))
            continue
        st, ratio = best
        enrs = list((await s.execute(select(Enrollment).where(Enrollment.student_id == st.id, Enrollment.active)
                                     .order_by(Enrollment.join_date))).scalars())
        for e in enrs:
            await s.refresh(e, ["group", "student"])
        tag = f"{name} → bazada «{st.full_name}»" + ("" if ratio == 1.0 else f" ({ratio:.0%} o'xshash — tekshiring)")
        if len(enrs) != 1:
            log.append(f"❓ {tag}: faol guruhi {len(enrs)} ta — qaysi guruh qarzi ekani aniq emas, YOZILMADI.")
            continue
        e = enrs[0]
        ms = await S.month_status(s, e, y, m)
        if amount > ms.payable:
            log.append(f"⚠️ {tag}: qarz {S.fmt_som(amount)} {month} oy to'lovidan ({S.fmt_som(ms.payable)}) katta — YOZILMADI, tekshiring.")
            continue
        need = ms.payable - amount                 # shuncha to'langan bo'lishi kerak
        delta = need - ms.paid
        if delta == 0:
            log.append(f"= {tag}: qarz allaqachon {S.fmt_som(ms.debt)} — o'zgarish yo'q.")
            continue
        if delta < 0:
            log.append(f"⚠️ {tag}: bazada {S.fmt_som(ms.paid)} to'langan, qarz {S.fmt_som(ms.debt)}; ro'yxat {S.fmt_som(amount)} — YOZILMADI, tekshiring.")
            continue
        log.append(f"✅ {tag}: {month} oy to'lovi {S.fmt_som(ms.payable)}, qarz {S.fmt_som(amount)} (oldindan to'langan deb {S.fmt_som(delta)} yoziladi)")
        if apply:
            # tarixiy yozuv: kassa, tushum, o'qituvchi ulushi va coinga ta'sir qilmaydi (created_at eski, usul «kochirish»)
            s.add(Payment(enrollment_id=e.id, month=month, amount=delta, method="kochirish", status="tasdiq",
                          paid_date=date(y, m, 1), batch=OLD_DEBT_BATCH, created_at=datetime(y - (m == 1), (m - 2) % 12 + 1, 1)))
    if apply:
        await s.commit()
    if missing:
        log.append("\n❌ BOTDA TOPILMADI yoki ANIQ EMAS (yozilmadi):")
        for name, amount, cand in missing:
            log.append(f"  • {name} — {S.fmt_som(amount)}" + (" · o'xshashlar: " + ", ".join(f"{x.full_name} ({r:.0%})" for x, r in cand) if cand else ""))
    return log


async def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("fizika"); a.add_argument("--from", dest="src"); a.add_argument("--to", dest="dst")
    b = sub.add_parser("chiqar"); b.add_argument("name")
    d = sub.add_parser("sinov"); d.add_argument("--guruh", action="append", default=[]); d.add_argument("--oquvchi", action="append", default=[])
    e = sub.add_parser("tarix"); e.add_argument("--oldin", default="2026-12-01")
    c = sub.add_parser("qarz"); c.add_argument("file"); c.add_argument("--month", default="2026-11"); c.add_argument("--unit", type=int, default=1000)
    for p in (a, b, c, d, e):
        p.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    async with Session() as s:
        if args.cmd == "fizika":
            out = await fizika(s, args.src, args.dst, args.apply)
        elif args.cmd == "sinov":
            out = await sinov(s, args.guruh, args.oquvchi, args.apply)
        elif args.cmd == "tarix":
            out = await tarix(s, date.fromisoformat(args.oldin), args.apply)
        elif args.cmd == "chiqar":
            out = await chiqar(s, args.name, args.apply)
        else:
            out = await qarz(s, parse_debts(args.file, args.unit), args.month, args.apply)
    print(("BAJARILDI" if args.apply else "KO'RISH (hech narsa yozilmadi; bajarish uchun --apply)") + "\n" + "\n".join(out))


if __name__ == "__main__":
    asyncio.run(main())
