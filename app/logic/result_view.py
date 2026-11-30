"""Qatnashchi kabineti: natija sahifasi uchun ma'lumot (mini-ilova JSON).

Faqat yakunlangan imtihon va qatnashchining o'z (yoki farzandining) natijasi uchun chaqiriladi.
Hamma raqamlar z.result dan olinadi — botdagi natija kartasi bilan bir xil bo'lishi shart.
"""
from __future__ import annotations

from app.logic import moc as M


def _num(x: float) -> float:
    return round(float(x), 1)


def gauge(sp: M.Spec, total: float, total_max: float) -> dict:
    """Ball shkalasi: darajalar chegarasi (o'sish tartibida), hozirgi o'rin va keyingi daraja."""
    lv = sorted([(float(a), b) for a, b in sp.levels if a > 0], key=lambda x: x[0])
    nxt = next(((a, b) for a, b in lv if a > total), None)
    return {"max": total_max, "levels": [{"at": a, "name": b} for a, b in lv],
            "next": {"name": nxt[1], "need": _num(nxt[0] - total)} if nxt else None}


def _status(kind: str, mx: int, a: str, k: str) -> str:
    if kind == "t":
        if a in ("-", "", "?"):
            return "blank"
        return "ok" if a == k else "bad"
    if not a.isdigit():
        return "blank"
    v = int(a)
    return "ok" if v >= mx else "part" if v > 0 else "bad"


def questions(sp: M.Spec, key: str, answers: str, seats_answers: list[str]) -> list[dict]:
    """Har savol: holat, o'quvchi javobi, kalit, qatnashchilar taqsimoti (test), tuzoq belgisi."""
    out = []
    kinds = sp.bubbles()
    n_all = max(1, len(seats_answers))
    for i, (kind, k) in enumerate(kinds):
        q = i + 1
        a = (answers or "")[i:i + 1] or "-"
        right = key[i:i + 1] if kind == "t" else ""
        item = {"n": q, "kind": kind, "a": a if a != "-" else "", "k": right,
                "st": _status(kind, k, a, right), "topic": sp.topics.get(q, "")}
        if kind == "t":
            cnt = {ch: 0 for ch in "ABCDEF"[:k]}
            for sa in seats_answers:
                ch = sa[i:i + 1]
                if ch in cnt:
                    cnt[ch] += 1
            dist = {ch: round(100 * v / n_all) for ch, v in cnt.items()}
            item["dist"] = dist
            wrong = [(v, ch) for ch, v in dist.items() if ch != right]
            top = max(wrong) if wrong else (0, "")
            item["trap"] = top[1] if right and top[0] > dist.get(right, 0) and top[0] >= 25 else ""
            item["right_pct"] = dist.get(right, 0)
        else:
            vals = [int(sa[i]) for sa in seats_answers if len(sa) > i and sa[i].isdigit()]
            item["mx"] = k
            item["avg"] = round(sum(vals) / len(vals), 1) if vals else 0
        out.append(item)
    return out


def sections(res: dict, others: list[dict]) -> list[dict]:
    """Bo'limlar: o'quvchi foizi va qatnashchilar o'rtachasi."""
    out = []
    for j, x in enumerate(res.get("sections", [])):
        mx = x.get("raw_max") or 0
        if not mx:
            continue
        you = 100 * (x.get("raw") or 0) / mx
        vals = []
        for r in others:
            ss = r.get("sections") or []
            if j < len(ss) and ss[j].get("raw_max"):
                vals.append(100 * (ss[j].get("raw") or 0) / ss[j]["raw_max"])
        out.append({"name": x["name"], "you": round(you), "avg": round(sum(vals) / len(vals)) if vals else 0,
                    "raw": x.get("raw") or 0, "raw_max": mx})
    return out


def weak_topics(res: dict, limit: int = 3) -> tuple[list[dict], dict | None]:
    """Eng ko'p xato qilingan mavzular va eng kuchli mavzu (result['topics'] = {mavzu: [to'g'ri, jami]})."""
    tp = res.get("topics") or {}
    rows = [(t, v[0], v[1]) for t, v in tp.items() if v and v[1]]
    weak = sorted([r for r in rows if r[1] / r[2] < 0.8], key=lambda r: (-(r[2] - r[1]), r[1] / r[2]))[:limit]
    strong = sorted([r for r in rows if r[2] >= 2], key=lambda r: (-(r[1] / r[2]), -r[2]))
    s = strong[0] if strong and strong[0][1] / strong[0][2] >= 0.8 else None
    return ([{"name": t, "miss": max(1, round(n - ok)), "n": round(n), "pct": round(100 * ok / n)} for t, ok, n in weak],
            {"name": s[0], "ok": round(s[1]), "n": round(s[2])} if s else None)


def histogram(totals: list[float], total_max: float, mine: float, bins: int = 10) -> dict:
    """Ball taqsimoti (10 ustun), o'quvchi ustuni va undan pastdagilar foizi."""
    if not totals or not total_max:
        return {"bars": [], "mine": -1, "better": 0}
    cnt = [0] * bins
    for t in totals:
        cnt[min(bins - 1, int(t / total_max * bins))] += 1
    lower = sum(1 for t in totals if t < mine)
    others = max(1, len(totals) - 1)
    return {"bars": cnt, "mine": min(bins - 1, int(mine / total_max * bins)),
            "better": round(100 * lower / others) if len(totals) > 1 else 0}


def parse_vmap(raw, n_questions: int = 100) -> tuple[dict[str, int] | None, str]:
    """Video yechim xaritasi: {"q": {"1": 6, "2": 95, …}} (savol raqami → soniya). Qaytaradi: (xarita, xato)."""
    q = raw.get("q") if isinstance(raw, dict) else None
    if not isinstance(q, dict) or not q:
        return None, "Fayl noto'g'ri: {\"q\": {\"1\": 6, …}} ko'rinishida bo'lishi kerak"
    out: dict[str, int] = {}
    for k, v in q.items():
        try:
            n, sec = int(k), int(v)
        except (TypeError, ValueError):
            return None, f"«{k}: {v}» — savol raqami va soniya butun son bo'lishi kerak"
        if not 1 <= n <= n_questions or not 0 <= sec <= 6 * 3600:
            return None, f"«{k}: {v}» — savol raqami 1–{n_questions}, soniya 0–21600 bo'lishi kerak"
        out[str(n)] = sec
    return out, ""


def detail(moc, sp: M.Spec, z, seats: list) -> dict:
    """Natija sahifasi uchun to'liq JSON."""
    res = z.result or {}
    private = bool((moc.meta or {}).get("attest"))        # attestatsiyada reyting, o'rin va o'rtacha ko'rsatilmaydi
    present = [] if private else [x for x in seats if x.result and not x.absent]
    key = (moc.keys or {}).get(z.variant or "A") or ""
    same_var = [x.answers or "" for x in present if (x.variant or "A") == (z.variant or "A")]
    weak, strong = weak_topics(res)
    sol = (moc.meta or {}).get("sol") or {}
    return {
        "private": private,
        "title": moc.title, "date": f"{moc.date:%d.%m.%Y}", "name": z.name or "",
        "total": res.get("total", 0), "total_txt": M.fmt_total(sp, res), "total_max": res.get("total_max", 0),
        "percent": res.get("percent", 0), "level": res.get("level") or "", "rank": None if private else res.get("rank"),
        "n": len(present), "mode": sp.mode,
        "gauge": gauge(sp, res.get("total", 0), res.get("total_max", 0)),
        "sections": sections(res, [x.result for x in present if x.id != z.id]),
        "questions": questions(sp, key, z.answers or "", same_var) if key else [],
        "weak": weak, "strong": strong,
        "hist": histogram([x.result.get("total", 0) for x in present], res.get("total_max", 0), res.get("total", 0)),
        "sol": {"pages": int(sol.get("pages") or 0), "video": sol.get("video") or "",
                "vmap": {str(k): int(v) for k, v in (sol.get("vmap") or {}).items()} if sol.get("video") else {}},
        "q_pages": int(((moc.booklets or {}).get(z.variant or "A") or (moc.booklets or {}).get("A") or {}).get("pages") or 0),
    }
