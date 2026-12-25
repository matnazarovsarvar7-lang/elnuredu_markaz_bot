"""O'quv yo'li: sof hisob-kitoblar va mavzular tuzilmasi.

Mavzu foizi: video dars 30, o'zlashtirish testi 50, uyga vazifa 20. Test 70% dan o'tsa mavzu tugaydi va
keyingisi ochiladi; istagan odam «baribir ochish» bilan oldinga o'ta oladi."""
from __future__ import annotations

import json
import random
from pathlib import Path

PASS = 70
SEED = Path(__file__).resolve().parents[1] / "content" / "seed.json"
TRACKS = {"m1": ("Matematika 1", "Kichik sinflar uchun"),
          "m2": ("Matematika 2", "Asosiy matematika, 5-sinfdan yuqori"),
          "gm": ("Geometriya", "Planimetriya va stereometriya"),
          "fz": ("Fizika", "Mavzulashgan, Milliy sertifikat"),
          "bi": ("Biologiya", "Mavzulashgan, Milliy sertifikat")}
N_LEVEL, N_SAMPLE, N_FULL, MIN_LEVEL = 10, 5, 45, 5
# --- mavzu tartibi: sozlanadigan sonlar shu yerda ---
N_TASK, N_EXIT, MIN_EXIT = 10, 15, 10       # vazifa va o'zlashtirish testi savollari; kamida shuncha savol bo'lsa test ochiladi
SPLIT_FROM = 25                             # qismga ajratilmagan bankda shuncha savol bo'lsa, vazifa va test savollari boshqa-boshqa
N_SECTION, N_BACK, MIN_SECTION = 30, 6, 20  # bo'lim nazorati: jami, shundan oldingi bo'limlardan, ochilishi uchun kamida
REVIEW = (1, 3, 7, 21, 45)                  # takrorlash oralig'i, kun
REVIEW_TOPICS, REVIEW_EACH = 6, 2           # bir takrorlashda ko'pi bilan nechta mavzu, har biridan nechta savol
QUIZ_TRIES = 2                              # videodagi savolga shuncha xatodan keyin tushuntirish ochiladi
MIX = {"oson": .5, "orta": .3, "qiyin": .2}


def seed() -> dict:
    return json.loads(SEED.read_text(encoding="utf-8"))


def shares(p) -> list:
    """[video dars, eski «yechilgan misol» qadami (endi hisobga kirmaydi), uyga vazifa (0..1), eng yaxshi test %]"""
    return [round(p.lesson or 0, 2), round(p.examples or 0, 2), round(p.practice or 0, 2), p.best or 0]


def pct(sh: list) -> int:
    return round(30 * sh[0] + 20 * sh[2] + .5 * sh[3])


def pick(rows: list, n: int, seen: set[int], rnd: random.Random | None = None) -> list:
    """n ta savol: avval ko'rilmaganlari, qiyinlik nisbati 50/30/20 ga yaqin. rows — .id va .level bor obyektlar."""
    rnd = rnd or random.Random()
    pool = list(rows)
    rnd.shuffle(pool)
    pool.sort(key=lambda q: q.id in seen)                 # barqaror saralash: ko'rilmaganlar oldinda
    out = []
    for lv, share in MIX.items():
        out += [q for q in pool if q.level == lv][:round(n * share)]
    got = {q.id for q in out}
    out += [q for q in pool if q.id not in got][:max(0, n - len(out))]
    order = {"oson": 0, "orta": 1, "qiyin": 2}
    return sorted(out[:n], key=lambda q: order.get(q.level, 1))


def spread(rows: list, n: int, seen: set[int], rnd: random.Random | None = None) -> list:
    """Nazorat va variant uchun n ta savol: mavzulardan teng, qiyinlik 50/30/20 ga yaqin, avval ko'rilmaganlari."""
    rnd = rnd or random.Random()
    pool = list(rows)
    rnd.shuffle(pool)
    key = lambda q: getattr(q, "link", None) or q.topic                                  # noqa: E731
    used: dict = {}
    out: list = []

    def take(cand: list, k: int) -> None:
        for _ in range(k):
            left = [q for q in cand if q not in out]
            if not left or len(out) >= n:
                return
            q = min(left, key=lambda q: (used.get(key(q), 0), q.id in seen))
            used[key(q)] = used.get(key(q), 0) + 1
            out.append(q)
    for lv, share in MIX.items():
        take([q for q in pool if q.level == lv], round(n * share))
    take(pool, n - len(out))
    order = {"oson": 0, "orta": 1, "qiyin": 2}
    return sorted(out, key=lambda q: order.get(q.level, 1))


def sizes(n0: int, nv: int, nx: int) -> tuple[int, int]:
    """(vazifa, o'zlashtirish testi) savollari soni. n0 — ajratilmagan, nv — vazifa, nx — chiqish savollari."""
    task = nv or (N_TASK if n0 >= N_TASK else 0)
    pool = nx or (n0 - N_TASK if not nv and n0 >= SPLIT_FROM else n0)
    return task, min(N_EXIT, pool) if pool >= MIN_EXIT else 0


def split(rows: list) -> tuple[list, list]:
    """Mavzu savollari → (vazifa, o'zlashtirish testi banki). Ajratilmagan bank doim bir xil bo'linadi: vazifadagi savol testda chiqmaydi."""
    v, x = [q for q in rows if q.part == "vazifa"], [q for q in rows if q.part == "chiqish"]
    rest = [q for q in rows if q.part not in ("vazifa", "chiqish")]
    if not v and len(rest) >= N_TASK:
        order = {"oson": 0, "orta": 1, "qiyin": 2}
        by = sorted(rest, key=lambda q: (order.get(q.level, 1), q.id))
        v = [by[int(i * len(by) / N_TASK)] for i in range(N_TASK)]
        if len(rest) >= SPLIT_FROM:
            rest = [q for q in rest if q not in v]
    return v, x or rest


def review_next(stage: int, ok: bool) -> tuple[int, int | None]:
    """Takrorlash natijasi → (yangi bosqich, necha kundan keyin; None — takrorlash tugadi). Xatoda bir bosqich orqaga va ertaga yana."""
    if not ok:
        return max(0, stage - 1), 1
    stage += 1
    return stage, REVIEW[stage] if stage < len(REVIEW) else None


def perm(n: int, rnd: random.Random | None = None) -> list[int]:
    p = list(range(n))
    (rnd or random.Random()).shuffle(p)
    return p


def minutes(n: int) -> int:
    """Vaqti yozilmagan imtihon: 45 savolga 150 daqiqa hisobidan."""
    return round(n * 150 / 45)


def percent(ok: int, n: int) -> int:
    return round(100 * ok / n) if n else 0


def start_topic(order: list[str], wrong: set[str]) -> str:
    """Daraja testidan keyin qayerdan boshlash: birinchi xato qilingan mavzu, xato bo'lmasa — oxirgi mavzudan keyingisi."""
    for c in order:
        if c in wrong:
            return c
    return ""
