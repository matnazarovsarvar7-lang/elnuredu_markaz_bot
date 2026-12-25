"""O'quv yo'li kontent fayli (.txt yoki .zip): o'qish va tekshirish. Bazaga tegmaydi.

Bitta faylda istalgancha bo'lim bo'ladi. Bo'lim «#NOM» qatoridan boshlanadi, ichida «kalit: qiymat» (keyingi
qatorlar ham shu kalitga tegishli). Mavzuda qaysi qism berilsa, o'sha qism to'liq almashadi, qolgani o'zgarmaydi.

#MAVZU m2-87      nomi, maqsad (A; B; C), video (YouTube)
#VIDEO            nomi, havola — mavzuda bir nechta video bo'lsa, har biri alohida; #VIDEOSAVOL o'zidan oldingi videoga tegishli
                  (havola yoki vaqt hali yo'q bo'lsa bo'sh qoldiriladi, saytda ko'rinmaydi)
#DARS             sarlavha, matn, formula (har qatorda bitta), izoh, chizma (<svg>…</svg>)   — bitta ekran
#MISOL            (saytda ko'rinmaydi: misolni ustoz videoda tushuntiradi) shart, savol, qadam (Nomi | ifoda; bir necha marta), tekshiruv
#VIDEOSAVOL       vaqt (2:35), savol, A)…E), javob, yechim — video shu joyda to'xtab, savol beradi
#VAZIFA           #SAVOL bilan bir xil: darsdan keyingi vazifa savollari
#CHIQISH          #SAVOL bilan bir xil: o'zlashtirish testi banki
#SAVOL            qaysi qismga tegishli bo'lsa ham bo'ladi, sayt o'zi ajratadi: qiyinlik, kichik, savol, chizma, A)…E), javob, yechim, namuna (ha)
                  yechim faqat xato javobda ochiladi. Bir necha qatorli bo'lsa: «1) Nomi» — qadam, «=» li va nuqtasiz qator — formula,
                  «Javob: …» — yashil katak, yechimdan keyingi «chizma:» — yechimning o'z chizmasi
#NAZORAT m2-87    bo'lim nazorati (kod — shu bo'limning istalgan mavzusi): vaqt, savollar (nechtasi beriladi), holat (yopiq)
#IMTIHON m2 1     sinov imtihoni (yo'l va tartib raqami): nomi, vaqt, savollar, izoh, holat (yopiq)
                  Ikkalasidan keyin #SAVOL lar keladi, «mavzu: m2-01» qatori savolni mavzuga bog'laydi
#TARTIB m1        bolim: Sonlar / m2-87 | Natural sonlar …   — mavzular tartibi
#MARKAZ           haqida, manzil, xarita, telefon, vaqt, telegram
#USTOZ            ism, fan, matn
#KURS             nomi, kimga, kunlar, narx
"""
from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field

from app.logic.learn import TRACKS

CODE = re.compile(r"^(m1|m2|gm|fz|bi)-\d{2,3}$")
KEYS = {"MAVZU": ("nomi", "maqsad", "video"), "VIDEO": ("nomi", "havola"), "DARS": ("sarlavha", "matn", "formula", "izoh", "chizma"),
        "MISOL": ("shart", "savol", "qadam", "tekshiruv"),
        "SAVOL": ("id", "variant", "manba", "mavzu", "qiyinlik", "kichik", "savol", "chizma", "javob", "yechim", "namuna"),
        "VIDEOSAVOL": ("vaqt", "savol", "javob", "yechim"),
        "NAZORAT": ("vaqt", "savollar", "holat"), "IMTIHON": ("nomi", "vaqt", "savollar", "izoh", "holat"),
        "MARKAZ": ("haqida", "manzil", "xarita", "telefon", "vaqt", "telegram"), "USTOZ": ("ism", "fan", "matn"),
        "KURS": ("nomi", "kimga", "kunlar", "narx")}
KEYS["VAZIFA"] = KEYS["CHIQISH"] = KEYS["SAVOL"]
ASK = ("SAVOL", "VAZIFA", "CHIQISH", "VIDEOSAVOL")
LEVELS = {"oson": "oson", "orta": "orta", "o'rta": "orta", "qiyin": "qiyin"}
MAX_TXT, MAX_ZIP, MAX_FILES = 5 * 2 ** 20, 80 * 2 ** 20, 400


@dataclass
class TopicPart:
    code: str
    title: str = ""
    goals: list | None = None
    video: str = ""
    lesson: list = field(default_factory=list)
    examples: list = field(default_factory=list)
    quiz: list = field(default_factory=list)
    videos: list = field(default_factory=list)                      # [{h, v, quiz}] — #VIDEO bo'limlari
    questions: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


@dataclass
class TestPart:
    """Tayyor nazorat yoki imtihon. ref: nazoratda bo'limdagi mavzu kodi, imtihonda «m2:1»."""
    kind: str
    ref: str
    title: str = ""
    note: str = ""
    minutes: int | None = None
    count: int | None = None
    closed: bool = False
    questions: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    @property
    def code(self) -> str:
        return f"{self.kind} {self.ref.replace(':', ' ')}"


@dataclass
class Pack:
    topics: dict[str, TopicPart] = field(default_factory=dict)
    tests: dict[str, TestPart] = field(default_factory=dict)
    order: dict[str, list] = field(default_factory=dict)            # m1 → [(bo'lim, [(kod, nom)])]
    site: dict = field(default_factory=dict)
    pdfs: dict[str, bytes] = field(default_factory=dict)
    errors: list = field(default_factory=list)

    @property
    def good(self) -> list[TopicPart]:
        return [t for t in self.topics.values() if not t.errors]

    @property
    def empty(self) -> bool:
        return not (self.good or any(not t.errors for t in self.tests.values()) or self.order or self.site or self.pdfs)


def norm(s: str) -> str:
    for ch in "‘’ʼʻ`´":
        s = s.replace(ch, "'")
    return s.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")


def youtube(s: str) -> str:
    """Havola yoki 11 belgili id → id; yaroqsiz bo'lsa bo'sh."""
    s = s.strip()
    m = re.search(r"(?:youtu\.be/|youtube(?:-nocookie)?\.com/(?:watch\?(?:[^\s#]*&)?v=|embed/|shorts/|live/))([\w-]{11})(?![\w-])", s)
    return m.group(1) if m else s if re.fullmatch(r"[\w-]{11}", s) else ""


def fields(kind: str, lines: list[str]) -> tuple[dict, dict]:
    """Bo'lim qatorlari → ({kalit: qiymat yoki ro'yxat (qadam)}, {harf: javob})."""
    out: dict = {}
    opts: dict = {}
    keys = "|".join(KEYS[kind])
    cur, svg, at = None, None, "chizma"                  # at — chizma kimniki: savolniki yoki yechimniki
    for ln in lines:
        if svg is not None:
            svg.append(ln)
            if "</svg>" in ln.lower():
                out[at], svg, cur = "\n".join(svg).strip(), None, "yechim" if at == "+chizma" else None
            continue
        m = re.match(rf"^\s*({keys})\s*:\s*(.*)$", ln, re.I)
        o = re.match(r"^\s*([A-Ea-e])\s*[).]\s*(.+)$", ln) if kind in ASK and "savol" in out and cur != "yechim" else None
        if m and cur == "yechim" and m.group(1).lower() == "javob" and ("javob" in out or not re.match(r"^[A-Ea-e]\)?\.?$", m.group(2).strip())):
            m = None                                     # yechim oxiridagi «Javob: 27» — harf emas, yechimning o'zi
        if m:
            cur, val = m.group(1).lower(), m.group(2).strip()
            if cur == "chizma":
                at = "+chizma" if "yechim" in out else "chizma"
                if val and "</svg>" in val.lower():
                    out[at], cur = val, "yechim" if at == "+chizma" else None
                else:
                    svg = [val] if val else []
            elif cur == "qadam":
                out.setdefault("qadam", []).append(val)
            else:
                out[cur] = f"{out[cur]}\n{val}" if out.get(cur) else val
        elif o:
            cur = "=" + o.group(1).upper()
            opts[cur[1]] = o.group(2).strip()
        elif ln.strip() and cur:
            t = ln.strip()
            if cur[0] == "=":
                opts[cur[1]] += " " + t
            elif cur == "qadam":
                out["qadam"][-1] += " " + t
            else:
                out[cur] += ("\n" if out[cur] else "") + t
        elif ln.strip():
            out.setdefault("?", ln.strip())
    if svg is not None:
        out[at] = "?"
    return out, opts


def _fig(f: dict, bad: list) -> str:
    v = f.get("chizma", "")
    if not v:
        return ""
    from app.logic.figures import check
    e = "chizma </svg> bilan yopilmagan" if v == "?" else check(v)
    if e:
        bad.append(e)
        return ""
    return v if "xmlns" in v[:300] else v.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)


def _math(texts: list[str], bad: list) -> None:
    t = "\n".join(x for x in texts if x)
    if t.count("[[") != t.count("]]"):
        bad.append("kasr [[ | ]] to'liq yopilmagan")
    if t.count("{{") != t.count("}}"):
        bad.append("sistema {{ ; }} to'liq yopilmagan")
    if any("|" not in x for x in re.findall(r"\[\[([^\[\]]*)\]\]", t)):
        bad.append("kasrda «|» yo'q")


def _dars(f, bad) -> dict:
    if not f.get("sarlavha"):
        bad.append("«sarlavha» yo'q")
    if not (f.get("matn") or f.get("formula") or f.get("chizma")):
        bad.append("«matn» yo'q")
    return {"h": f.get("sarlavha", "")[:120], "p": f.get("matn", ""), "f": [x for x in f.get("formula", "").split("\n") if x],
            "n": f.get("izoh", ""), "fig": _fig(f, bad)}


def _misol(f, bad) -> dict:
    st = [[y.strip() for y in x.split("|", 1)] for x in f.get("qadam", [])]
    if not f.get("savol"):
        bad.append("«savol» yo'q")
    if not st:
        bad.append("birorta «qadam» yo'q")
    if any(len(x) < 2 or not x[1] or "[[" in x[0] for x in st):
        bad.append("har «qadam» «Nomi | ifoda» ko'rinishida bo'lsin")
    return {"d": f.get("shart", ""), "q": f.get("savol", ""), "st": st, "c": f.get("tekshiruv", "")}


def _savol(f, o, bad) -> dict:
    letters = "".join(sorted(o))
    if not f.get("savol"):
        bad.append("savol matni yo'q")
    if letters not in ("ABCD", "ABCDE"):
        bad.append("javoblar A) dan D) yoki E) gacha to'liq bo'lsin")
    ans = f.get("javob", "").strip().upper()[:1]
    if not ans or ans not in letters:
        bad.append("«javob» harfi noto'g'ri")
    lv = LEVELS.get(f.get("qiyinlik", "oson").strip().lower())
    if not lv:
        bad.append("«qiyinlik»: oson, orta yoki qiyin")
    vals = [o[x] for x in letters]
    if len({re.sub(r"\s+", "", v) for v in vals}) < len(vals):
        bad.append("ikkita javob bir xil")
    link = f.get("mavzu", "").strip().lower()
    link = link if CODE.match(link) else None
    return {"level": lv or "oson", "link": link, "sub": " ".join((f.get("kichik") or ("" if link else f.get("mavzu")) or "").split())[:120], "text": f.get("savol", ""),
            "options": vals, "answer": letters.find(ans), "solution": "\n".join(x for x in (_fig({"chizma": f.get("+chizma", "")}, bad), f.get("yechim", "")) if x), "figure": _fig(f, bad) or None,
            "sample": f.get("namuna", "").strip().lower() in ("ha", "1", "true")}


def _link(x: str) -> str:
    x = x.strip()
    return youtube(x) or (x if re.match(r"^https://[^\s\"'<>]+\.(mp4|webm)$", x) else "")


def _quiz(f, o, bad) -> dict:
    raw = f.get("vaqt", "").strip()
    t = [int(x) for x in re.findall(r"\d+", raw)]
    if raw and not re.match(r"^\d+(:\d{1,2}){0,2}$", raw):
        bad.append("«vaqt» 2:35 ko'rinishida bo'lsin")
    letters = "".join(sorted(o))
    if not f.get("savol"):
        bad.append("savol matni yo'q")
    if letters not in ("AB", "ABC", "ABCD", "ABCDE") or len(set(o.values())) < len(o):
        bad.append("2-5 ta turli javob bo'lsin")
    ans = f.get("javob", "").strip().upper()[:1]
    if not ans or ans not in letters:
        bad.append("«javob» harfi noto'g'ri")
    sec = 0
    for x in t[:3]:
        sec = sec * 60 + x
    return {"t": sec if raw else None, "q": f.get("savol", ""), "o": [o[x] for x in letters], "a": letters.find(ans), "s": f.get("yechim", "")}


def _order(track: str, lines: list[str], p: Pack) -> None:
    secs: list = []
    for ln in lines:
        t = ln.strip()
        m = re.match(r"^bo'?lim\s*:\s*(.+)$", t, re.I)
        if m:
            secs.append((m.group(1).strip()[:80], []))
        elif t:
            c, _, name = (x.strip() for x in t.partition("|"))
            if not CODE.match(c) or not c.startswith(track + "-"):
                p.errors.append(f"#TARTIB {track}: «{t[:40]}» — «{track}-01 | Mavzu nomi» ko'rinishida bo'lsin")
                return
            if not secs:
                p.errors.append(f"#TARTIB {track}: avval «bolim: …» yozilsin")
                return
            secs[-1][1].append((c, name[:120]))
    codes = [c for _, l in secs for c, _ in l]
    if len(codes) != len(set(codes)):
        p.errors.append(f"#TARTIB {track}: bir kod ikki marta yozilgan")
    elif not codes or any(not l for _, l in secs):
        p.errors.append(f"#TARTIB {track}: bo'sh bo'lim bor")
    else:
        p.order[track] = secs


def _test(kind: str, arg: str, f: dict, p: Pack) -> TestPart | None:
    m = re.match(r"^([a-z]\w)[\s:]+(\d{1,3})$", arg)
    if kind == "NAZORAT" and not CODE.match(arg):
        p.errors.append("#NAZORAT dan keyin shu bo'limdagi mavzu kodi yozilsin, masalan #NAZORAT m2-87")
        return None
    if kind == "IMTIHON" and not (m and m.group(1) in TRACKS and int(m.group(2))):
        p.errors.append("#IMTIHON dan keyin yo'l va raqam yozilsin, masalan #IMTIHON m2 1")
        return None
    t = TestPart(kind.lower(), arg if kind == "NAZORAT" else f"{m.group(1)}:{int(m.group(2))}")
    if t.code in p.tests:
        t = p.tests[t.code]
        t.errors.append("faylda ikki marta yozilgan")
        return t
    t.title = f.get("nomi", "")[:120] or (f"{int(m.group(2))}-sinov imtihoni" if kind == "IMTIHON" else "")
    t.note, t.closed = f.get("izoh", "")[:1000], f.get("holat", "").strip().lower() == "yopiq"
    for key, attr, top in (("vaqt", "minutes", 300), ("savollar", "count", 200)):
        if f.get(key):
            v = re.match(r"^\s*(\d+)", f[key])
            if v and 0 < int(v.group(1)) <= top:
                setattr(t, attr, int(v.group(1)))
            else:
                t.errors.append(f"«{key}» 1 dan {top} gacha son bo'lsin")
    p.tests[t.code] = t
    return t


def parse_text(raw: str, p: Pack | None = None) -> Pack:
    p = p or Pack()
    raw = norm(raw)
    parts = re.split(r"^[ \t]*#([A-Z]+)[ \t]*([^\n]*)$", raw, flags=re.M)
    if len(parts) < 3:
        p.errors.append("Faylda «#MAVZU» kabi bo'lim topilmadi")
        return p
    cur: TopicPart | TestPart | None = None
    num: dict = {}
    skip = False
    for kind, arg, body in zip(parts[1::3], parts[2::3], parts[3::3]):
        arg, lines = arg.strip().lower(), body.split("\n")
        if kind == "OXIRI":
            continue
        if kind == "TARTIB":
            if arg in TRACKS:
                _order(arg, lines, p)
            else:
                p.errors.append(f"#TARTIB dan keyin {', '.join(TRACKS)} dan biri yozilsin")
            continue
        if kind not in KEYS:
            p.errors.append(f"«#{kind}» degan bo'lim yo'q")
            continue
        f, o = fields(kind, lines)
        if kind in ("MARKAZ", "USTOZ", "KURS"):
            if kind == "MARKAZ":
                mk = {k: v[:1500] for k, v in f.items() if k != "?" and v}
                if not mk:
                    p.errors.append("#MARKAZ: ichi bo'sh")
                    continue
                p.site["markaz"] = mk
                x = mk.get("xarita", "")
                if x and not re.match(r"^https://\S+$", x):
                    p.errors.append("#MARKAZ: «xarita» https:// havola bo'lsin")
                    mk.pop("xarita")
            else:
                need = "ism" if kind == "USTOZ" else "nomi"
                if f.get(need):
                    p.site.setdefault(kind.lower(), []).append({k: v[:600] for k, v in f.items() if k != "?" and v})
                else:
                    p.errors.append(f"#{kind}: «{need}» yo'q")
            continue
        if kind in ("NAZORAT", "IMTIHON"):
            cur = _test(kind, arg, f, p)
            skip = cur is None
            continue
        if kind == "MAVZU":
            skip = not CODE.match(arg)
            if skip:
                p.errors.append(f"#MAVZU «{arg[:20]}»: kod m2-87 ko'rinishida bo'lsin")
                continue
            cur = p.topics.setdefault(arg, TopicPart(arg))
            cur.title = f.get("nomi", "")[:120] or cur.title
            if "maqsad" in f:
                cur.goals = [x.strip()[:120] for x in re.split(r"[;\n]", f["maqsad"]) if x.strip()]
            if f.get("video"):
                cur.video = _link(f["video"])
                if not cur.video:
                    cur.errors.append("video YouTube yoki https://….mp4 havolasi bo'lsin")
            continue
        if skip:
            continue
        if cur is None:
            p.errors.append(f"#{kind} dan oldin «#MAVZU kod» yozilsin")
            continue
        n = num[(cur.code, kind)] = num.get((cur.code, kind), 0) + 1
        bad: list[str] = []
        if isinstance(cur, TestPart) and kind not in ("SAVOL",):
            cur.errors.append(f"#{kind} faqat #MAVZU ichida bo'ladi")
            continue
        if kind == "DARS":
            cur.lesson.append(_dars(f, bad))
        elif kind == "MISOL":
            cur.examples.append(_misol(f, bad))
        elif kind == "VIDEO":
            v = _link(f.get("havola", ""))
            if f.get("havola") and not v:
                bad.append("havola YouTube yoki https://….mp4 bo'lsin")
            cur.videos.append({"h": f.get("nomi", "")[:120], "v": v, "quiz": []})
        elif kind == "VIDEOSAVOL":
            (cur.videos[-1]["quiz"] if cur.videos else cur.quiz).append(_quiz(f, o, bad))
        else:
            cur.questions.append({**_savol(f, o, bad), "part": kind.lower() if kind != "SAVOL" else None})
        _math([v if isinstance(v, str) else "\n".join(v) for k, v in f.items() if k not in ("chizma", "+chizma", "qadam")]
              + [x.split("|", 1)[-1] for x in f.get("qadam", [])] + list(o.values()), bad)
        if bad:
            name = {"VIDEOSAVOL": "video savoli", "CHIQISH": "chiqish savoli"}.get(kind, kind.lower())
            cur.errors.append(f"{n}-{name}: " + "; ".join(bad))
    return p


def finish(p: Pack) -> Pack:
    """Umumiy tekshiruv: takror savollar (xato), kam savol va yechimsiz savollar (ogohlantirish)."""
    for t in [*p.topics.values(), *p.tests.values()]:
        qs = t.questions
        seen: dict = {}
        for i, q in enumerate(qs, 1):
            k = re.sub(r"\W+", "", q["text"].lower()) + "|" + "|".join(sorted(q["options"])) + (q["figure"] or "")
            if k in seen:
                t.errors.append(f"{i}-savol {seen[k]}-savolning takrori")
            seen[k] = i
        if isinstance(t, TestPart):
            if t.closed:
                continue
            if len(qs) < 10:
                t.errors.append(f"{len(qs)} ta savol, kamida 10 ta kerak")
            if t.count and t.count > len(qs):
                t.errors.append(f"«savollar: {t.count}», lekin faylda {len(qs)} ta savol bor")
            no = sum(not q["link"] for q in qs)
            if no:
                t.warnings.append(f"{no} ta savolda «mavzu» kodi yo'q, tahlilga kirmaydi")
        if qs:
            nx = sum(q["part"] == "chiqish" for q in qs)
            if isinstance(t, TopicPart) and any(q["part"] for q in qs):
                if nx and nx < 10:
                    t.warnings.append(f"o'zlashtirish testida {nx} ta savol: test ochilmaydi, kamida 10 ta kerak")
                elif nx and nx < 30:
                    t.warnings.append(f"o'zlashtirish testida {nx} ta savol: qayta urinishda bir qismi takrorlanadi, 30 ta bo'lsa yaxshi")
            elif len(qs) < 20 and isinstance(t, TopicPart):
                t.warnings.append(f"{len(qs)} ta savol: " + ("vazifa va o'zlashtirish testi ochilmaydi, kamida 10 ta kerak" if len(qs) < 10 else "vazifa va o'zlashtirish testida savollar takrorlanadi"))
            no = sum(not q["solution"] for q in qs)
            if no:
                t.warnings.append(f"{no} ta savolda yechim yo'q")
        if isinstance(t, TopicPart):
            if t.videos and (t.video or t.quiz):
                t.errors.append("#VIDEO bo'lsa, #MAVZU dagi «video» bo'sh qolsin va hamma #VIDEOSAVOL #VIDEO dan keyin tursin")
            for qz in [t.quiz, *(x["quiz"] for x in t.videos)]:
                qz.sort(key=lambda x: (x["t"] is None, x["t"] or 0))
                at = [x["t"] for x in qz if x["t"] is not None]
                if len(set(at)) < len(at):
                    t.errors.append("ikkita video savoli bir vaqtda turibdi")
                if len(at) < len(qz):
                    t.warnings.append(f"{len(qz) - len(at)} ta video savolida vaqt yo'q, saytda hali chiqmaydi")
            no = sum(not x["v"] for x in t.videos)
            if no:
                t.warnings.append(f"{no} ta videoda havola yo'q, saytda hali chiqmaydi")
        if isinstance(t, TopicPart) and not (t.title or t.goals is not None or t.video or t.quiz or t.videos or t.lesson or t.examples or qs or t.errors):
            t.errors.append("ichi bo'sh")
    return p


def _decode(b: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16"):
        try:
            return b.decode(enc)
        except UnicodeError:
            continue
    raise ValueError("matn UTF-8 da saqlanmagan")


def read(name: str, data: bytes) -> Pack:
    """Fayl → Pack. Zip ichida: .txt fayllar va kod bilan nomlangan PDF (m2-87.pdf)."""
    p = Pack()
    if not name.lower().endswith(".zip"):
        if len(data) > MAX_TXT:
            p.errors.append("Matn fayl 5 MB dan katta")
            return p
        try:
            return finish(parse_text(_decode(data), p))
        except ValueError as e:
            p.errors.append(f"Fayl o'qilmadi: {e}")
            return p
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        items = [i for i in z.infolist() if not i.is_dir() and "__MACOSX" not in i.filename and not i.filename.split("/")[-1].startswith(".")]
        if len(items) > MAX_FILES or sum(i.file_size for i in items) > MAX_ZIP:
            p.errors.append("Zip juda katta (ochilganda 80 MB, 400 fayl gacha)")
            return p
        for i in sorted(items, key=lambda x: x.filename):
            base = i.filename.split("/")[-1]
            low = base.lower()
            if low.endswith(".txt"):
                q = parse_text(_decode(z.read(i)))
                dup = set(q.topics) & set(p.topics)
                p.errors += [f"{base}: {e}" for e in q.errors] + [f"{base}: {c} boshqa faylda ham bor" for c in sorted(dup)]
                for c, t in q.topics.items():
                    if c in dup:
                        p.topics[c].errors.append("ikki faylda berilgan")
                    else:
                        p.topics[c] = t
                p.errors += [f"{base}: {c} boshqa faylda ham bor" for c in sorted(set(q.tests) & set(p.tests))]
                p.tests = q.tests | p.tests
                p.order |= q.order
                for k, v in q.site.items():
                    p.site[k] = p.site[k] + v if isinstance(v, list) and k in p.site else v
            elif low.endswith(".pdf"):
                m = re.match(r"^((?:m1|m2|gm|fz|bi)-\d{2,3})(?!\d)", low)
                b = z.read(i) if m else b""
                if not m:
                    p.errors.append(f"{base}: PDF nomi mavzu kodi bilan boshlansin (m2-87.pdf)")
                elif b[:4] != b"%PDF":
                    p.errors.append(f"{base}: PDF emas")
                else:
                    p.pdfs[m.group(1)] = b
            else:
                p.errors.append(f"{base}: faqat .txt va .pdf olinadi")
    except (zipfile.BadZipFile, ValueError, RuntimeError, NotImplementedError) as e:
        p.errors.append(f"Zip o'qilmadi: {e}")
    if not (p.topics or p.tests or p.order or p.site or p.pdfs or p.errors):
        p.errors.append("Zip ichida .txt yoki .pdf topilmadi")
    return finish(p)


def links(text: str) -> tuple[dict[str, str], list[str]]:
    """Xabardagi «m2-87 https://youtu.be/…» qatorlari → ({kod: video id}, xato qatorlar). «m2-87 2 https…» — 2-video, kaliti m2-87:2."""
    ok, bad = {}, []
    for ln in norm(text).split("\n"):
        w = ln.split()
        if not w:
            continue
        c, v = w[0].lower().strip(":-|"), next((youtube(x) for x in w[1:] if youtube(x)), "")
        if CODE.match(c) and v:
            n = int(w[1]) if len(w) > 2 and re.match(r"^[1-9]$", w[1]) else 1
            ok[c if n == 1 else f"{c}:{n}"] = v
        else:
            bad.append(ln.strip()[:60])
    return ok, bad


TEST_TEMPLATE = """#NAZORAT m2-87
vaqt: 30
savollar: 20

#SAVOL
qiyinlik: oson
mavzu: m2-01
savol: Quyidagi sonlardan qaysi biri 9 ga bo'linadi?
A) 234
B) 235
C) 236
D) 239
javob: A
yechim: 2 + 3 + 4 = 9, demak 234 soni 9 ga bo'linadi.

#IMTIHON m2 1
nomi: 1-sinov imtihoni
vaqt: 150
izoh: Kalkulyator ishlatilmaydi.

#SAVOL
qiyinlik: orta
mavzu: m2-104
savol: x² − 5x + 6 = 0 tenglamaning katta ildizini toping.
A) 1
B) 2
C) 3
D) 6
javob: C
yechim: D = 25 − 24 = 1, x = (5 ± 1) : 2. Ildizlar 2 va 3, kattasi 3.

#OXIRI
"""

TEMPLATE = """#MAVZU m2-87
nomi: Natural sonlar va ular ustida amallar
maqsad: Sonning xonalari; Amallar tartibi; Bo'linish belgilari
video:

#VIDEOSAVOL
vaqt: 2:35
savol: 2 + 3 · 4 da qaysi amal birinchi bajariladi?
A) Qo'shish
B) Ko'paytirish
javob: B
yechim: Qavs bo'lmasa, ko'paytirish qo'shishdan oldin bajariladi.

#DARS
sarlavha: Amallar tartibi
matn: Avval qavs ichi, keyin ko'paytirish va bo'lish, oxirida qo'shish va ayirish bajariladi.
formula: 2 + 3 · 4 = 2 + 12 = 14
(2 + 3) · 4 = 5 · 4 = 20
izoh: Bir xil darajadagi amallar chapdan o'ngga bajariladi.

#VAZIFA
qiyinlik: oson
kichik: Amallar tartibi
savol: 20 − 2 · 6 ni hisoblang.
A) 8
B) 12
C) 14
D) 108
javob: A
yechim: Avval ko'paytirish: 2 · 6 = 12. Keyin 20 − 12 = 8.

#CHIQISH
qiyinlik: oson
kichik: Amallar tartibi
savol: 30 − 18 : 6 ni hisoblang.
A) 2
B) 12
C) 24
D) 27
javob: D
yechim: 1) Avval bo'lish
Qavs yo'q, shuning uchun bo'lish ayirishdan oldin bajariladi.
18 : 6 = 3
2) Keyin ayirish
30 − 3 = 27
Javob: 27

#OXIRI
"""
