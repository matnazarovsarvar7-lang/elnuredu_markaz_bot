"""Savol matnidagi matematikani varaqda haqiqiy ko'rinishda chizish.

Yozuv (AI shu qoidada yozadi; bot ham oddiyroq yozilgan holatlarni o'zi tanib oladi):
  • kasr:          [[surat | maxraj]]      — ichma-ich ham bo'ladi, ichida ildiz ham bo'lishi mumkin
  • aralash kasr:  2[[1 | 3]]  yoki  «2 1/3»  (butun qism kasr chizig'i markazida)
  • oddiy kasr:    «7/12», «3x/4», «(x + 1)/(x − 1)» — raqamli yoki qavsli bo'lsa avtomatik kasr;
                   «m/s», «km/soat» kabi birlik yozuvlari o'zgarmaydi
  • ildiz:         √(ifoda) — ichma-ich: √(7 − 4√(3));  ∛(…), ∜(…), ⁵√(…);  √3, √x — oddiy matn
  • sistema:       {{tenglama; tenglama}}  (sheets.py figurali qavs chizadi)
Qavs ichida kasr/ildiz bo'lsa qavslar ifoda balandligiga cho'ziladi: (½)⁻².
"""
from __future__ import annotations

import re

from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import Flowable

_PAREN = r"\((?:[^()]|\([^()]*\))*\)"
_ATOM = r"[0-9A-Za-z²³⁴⁵ⁿ√π·.,]+"
_SIDE = rf"(?:{_PAREN})+|{_ATOM}"
AUTO = re.compile(rf"(?<![\w)²³⁴/.,])({_SIDE})\s*/\s*({_SIDE})(?![\w/²³⁴(])")
MIXED = re.compile(r"(?<![\w/.,²³⁴])(\d+)\s+(\d+)\s*/\s*(\d+)(?![\w/²³⁴.,]\w|[\w/²³⁴(])")
_UNIT = re.compile(r"^[A-Za-zµΩ°]{2,}\d?$")
IDX = {"∛": "3", "∜": "4", "³": "3", "⁴": "4", "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9"}


# ============================== 1. Tahlil (matn → daraxt) ==============================
def _close(s: str, i: int, op: str, cl: str) -> int:
    """s[i:] op bilan boshlanadi; mos yopilish oxiridan keyingi indeks (yo'q bo'lsa −1). Ichma-ich hisoblanadi."""
    depth, j, n = 0, i, len(s)
    while j < n:
        if s.startswith(op, j):
            depth += 1
            j += len(op)
        elif s.startswith(cl, j):
            depth -= 1
            j += len(cl)
            if depth == 0:
                return j
        else:
            j += 1
    return -1


def _bar(inner: str) -> int | None:
    """Kasr ichidagi eng tashqi «|» o'rni (ichki [[ ]] va qavslar hisobga olinadi)."""
    d = p = 0
    i = 0
    while i < len(inner):
        if inner.startswith("[[", i):
            d += 1
            i += 2
            continue
        if inner.startswith("]]", i):
            d -= 1
            i += 2
            continue
        ch = inner[i]
        p += ch == "("
        p -= ch == ")"
        if ch == "|" and d == 0 and p == 0:
            return i
        i += 1
    return None


def _strip(p: str) -> str:
    p = p.strip()
    if p.startswith("(") and p.endswith(")") and _close(p, 0, "(", ")") == len(p):
        return p[1:-1].strip()
    return p


def _ok_auto(a: str, b: str) -> bool:
    if a.startswith("(") or b.startswith("("):
        return True
    if not (re.search(r"\d", a) or re.search(r"\d", b)):
        return False                                   # m/s, km/soat, va/yoki, a/b
    return not (_UNIT.match(a) or _UNIT.match(b))      # cm3/…, soat/… — birlik


def _auto(txt: str) -> list:
    """Matn bo'lagidagi oddiy «7/12», «2 1/3», «(x+1)/(x−1)» ni kasr tuguniga aylantiradi."""
    marks = []
    for m in MIXED.finditer(txt):
        marks.append((m.start(), m.end(), "m", m))
    for m in AUTO.finditer(txt):
        a, b = m.group(1), m.group(2)
        e = m.end()
        tail = len(b) - len(b.rstrip(".,"))              # gap oxiridagi nuqta/vergul kasrga kirmaydi
        if tail:
            b, e = b[:-tail], e - tail
        if not b or not _ok_auto(a, b):
            continue
        marks.append((m.start(), e, "a", (a, b)))
    marks.sort(key=lambda z: (z[0], z[2] != "m"))
    out, pos = [], 0
    for s, e, kind, m in marks:
        if s < pos:
            continue
        if s > pos:
            out.append(("t", txt[pos:s]))
        if kind == "m":
            out.append(("f", [("t", m.group(2))], [("t", m.group(3))], m.group(1)))
        else:
            a, b = m
            out.append(("f", parse(_strip(a)), parse(_strip(b)), None))
        pos = e
    if pos < len(txt):
        out.append(("t", txt[pos:]))
    return out


def parse(s: str) -> list:
    """[("t", matn) | ("f", surat, maxraj, butun|None) | ("r", ichi, daraja|None) | ("p", ichi)]"""
    s = s or ""
    out: list = []
    buf: list[str] = []

    def flush():
        if buf:
            txt = "".join(buf)
            buf.clear()
            out.extend(_auto(txt))

    i, n = 0, len(s)
    while i < n:
        if s.startswith("[[", i):
            j = _close(s, i, "[[", "]]")
            k = _bar(s[i + 2:j - 2]) if j > 0 else None
            if j > 0 and k is not None:
                inner = s[i + 2:j - 2]
                whole = None
                m = re.search(r"(?<![\w.,²³⁴])(\d+)$", "".join(buf))    # «2[[1|3]]» — butun qism kasrga yopishgan
                if m:
                    whole = m.group(1)
                    cur = "".join(buf)
                    buf[:] = [cur[:m.start()]]
                flush()
                out.append(("f", parse(inner[:k]), parse(inner[k + 1:]), whole))
                i = j
                continue
        ch = s[i]
        # ildiz: √(…)  ∛(…)  ∜(…)  ⁵√(…)  √[[a|b]]
        idx, k = None, None
        if ch == "√":
            k = i + 1
        elif ch in "∛∜":
            idx, k = IDX[ch], i + 1
        elif ch in "³⁴⁵⁶⁷⁸⁹" and s[i + 1:i + 2] == "√" and not (i and (s[i - 1].isalnum() or s[i - 1] in ")²³")):
            idx, k = IDX[ch], i + 2
        if k is not None and k < n and (s[k] == "(" or s.startswith("[[", k)):
            j = _close(s, k, "(", ")") if s[k] == "(" else _close(s, k, "[[", "]]")
            if j > 0:
                body = s[k + 1:j - 1] if s[k] == "(" else s[k:j]
                flush()
                out.append(("r", parse(body), idx))
                i = j
                continue
        if ch == "(":
            j = _close(s, i, "(", ")")
            if j > 0:
                inner = parse(s[i + 1:j - 1])
                if all(x[0] == "t" for x in inner):
                    buf.append("(" + "".join(x[1] for x in inner) + ")")
                else:
                    flush()
                    out.append(("p", inner))
                i = j
                continue
        buf.append(ch)
        i += 1
    flush()
    return out


def tokens(text: str) -> list:
    return parse(text)


def has_fraction(text: str) -> bool:
    """Matnda kasr, ildiz (qavsli) yoki cho'ziladigan qavs bor — PDF'da MathPara bilan chiziladi."""
    return any(t[0] != "t" for t in parse(text or ""))


def _plain(nodes: list) -> str:
    out = []
    for t in nodes:
        if t[0] == "t":
            out.append(t[1])
        elif t[0] == "f":
            a, b = _plain(t[1]).strip(), _plain(t[2]).strip()
            def wrap(x):
                return x if re.fullmatch(r"[\w²³⁴√π.,]+|\(.*\)", x) and not re.search(r"[+\-−·:]", x.strip("()")) \
                    or re.fullmatch(r"[\w²³⁴√π.,]+", x) else f"({x})"
            frac = f"{wrap(a)}/{wrap(b)}"
            out.append((f"{t[3]} " if t[3] else "") + frac)
        elif t[0] == "r":
            out.append(("" if not t[2] else {"3": "∛", "4": "∜"}.get(t[2], "⁰¹²³⁴⁵⁶⁷⁸⁹"[int(t[2])] if t[2].isdigit() and len(t[2]) == 1 else "")) + "√(" + _plain(t[1]).strip() + ")")
        else:
            out.append("(" + _plain(t[1]) + ")")
    return "".join(out)


def plain(text: str) -> str:
    """Telegram matni uchun: [[a|b]] → a/b yoki (a)/(b); 2[[1|3]] → 2 1/3; ichma-ich ham."""
    return _plain(parse(text or ""))


# ============================== 2. Joylashtirish (daraxt → qutilar) ==============================
class _Box:
    w = asc = desc = 0.0

    def draw(self, c, x: float, y: float) -> None:       # y — shu qutining asosiy chizig'i (baseline)
        raise NotImplementedError


class _Text(_Box):
    def __init__(self, text: str, font: str, size: float):
        self.t, self.font, self.size = text, font, size
        self.w = stringWidth(text, font, size)
        self.asc, self.desc = size * 0.78, size * 0.22

    def draw(self, c, x, y):
        c.setFont(self.font, self.size)
        c.drawString(x, y, self.t)


class _Row(_Box):
    def __init__(self, kids: list[_Box], size: float):
        self.kids = kids
        self.w = sum(k.w for k in kids)
        self.asc = max([k.asc for k in kids] + [size * 0.78])
        self.desc = max([k.desc for k in kids] + [size * 0.22])

    def draw(self, c, x, y):
        for k in self.kids:
            k.draw(c, x, y)
            x += k.w


class _Frac(_Box):
    AXIS = 0.30

    def __init__(self, num: _Row, den: _Row, whole: _Text | None, size: float):
        self.num, self.den, self.whole, self.s = num, den, whole, size
        self.ax = size * self.AXIS
        self.bw = max(num.w, den.w) + 6
        self.ww = (whole.w + 1.5) if whole else 0.0
        self.w = self.ww + self.bw
        self.nup = self.ax + 1.8 + num.desc
        self.dn = self.ax - 1.8 - den.asc               # maxraj asosiy chizig'i: y + dn (manfiy)
        self.asc = self.nup + num.asc
        self.desc = max(den.desc - self.dn, 0.0)

    def draw(self, c, x, y):
        if self.whole:
            self.whole.draw(c, x, y)
        bx = x + self.ww
        self.num.draw(c, bx + (self.bw - self.num.w) / 2, y + self.nup)
        self.den.draw(c, bx + (self.bw - self.den.w) / 2, y + self.dn)
        c.setLineWidth(0.7)
        c.line(bx + 1.2, y + self.ax, bx + self.bw - 1.2, y + self.ax)


class _Rad(_Box):
    def __init__(self, body: _Row, idx: _Text | None, size: float):
        self.body, self.idx, self.s = body, idx, size
        self.top = max(body.asc, size * 0.78) + 2.4
        self.bot = -max(body.desc, size * 0.2)
        self.sw = size * 0.62
        self.iw = idx.w + 0.5 if idx else 0.0
        self.w = self.iw + self.sw + body.w + 3.5
        self.asc, self.desc = self.top + 1.0, -self.bot

    def draw(self, c, x, y):
        x0, h = x + self.iw, self.top - self.bot
        p = c.beginPath()
        p.moveTo(x0, y + self.bot + 0.40 * h)
        p.lineTo(x0 + 0.22 * self.sw, y + self.bot + 0.48 * h)
        p.lineTo(x0 + 0.50 * self.sw, y + self.bot)
        p.lineTo(x0 + self.sw, y + self.top)
        p.lineTo(x0 + self.sw + self.body.w + 2.5, y + self.top)
        c.setLineWidth(0.8)
        c.drawPath(p, stroke=1, fill=0)
        if self.idx:
            self.idx.draw(c, x, y + self.bot + 0.58 * h)
        self.body.draw(c, x0 + self.sw + 1.2, y)


class _Par(_Box):
    def __init__(self, body: _Row, size: float):
        self.body = body
        self.pw = max(3.2, size * 0.3)
        self.w = body.w + 2 * self.pw + 1.5
        self.asc, self.desc = body.asc + 1.0, body.desc + 1.0

    def draw(self, c, x, y):
        yb, yt, pw = y - self.desc, y + self.asc, self.pw
        h = yt - yb
        c.setLineWidth(0.8)
        p = c.beginPath()
        p.moveTo(x + pw * 0.9, yt)
        p.curveTo(x + pw * 0.05, yb + 0.78 * h, x + pw * 0.05, yb + 0.22 * h, x + pw * 0.9, yb)
        c.drawPath(p, stroke=1, fill=0)
        xr = x + self.w - pw * 0.9 - 0.75
        q = c.beginPath()
        q.moveTo(xr, yt)
        q.curveTo(xr + pw * 0.85, yb + 0.78 * h, xr + pw * 0.85, yb + 0.22 * h, xr, yb)
        c.drawPath(q, stroke=1, fill=0)
        self.body.draw(c, x + pw + 0.75, y)


def _build(nodes: list, font: str, size: float, depth: int = 0) -> _Row:
    kids: list[_Box] = []
    sub = size * (0.92 if depth == 0 else 0.84)
    for t in nodes:
        if t[0] == "t":
            if t[1]:
                kids.append(_Text(t[1], font, size))
        elif t[0] == "f":
            kids.append(_Frac(_build(t[1], font, sub, depth + 1), _build(t[2], font, sub, depth + 1),
                              _Text(t[3], font, size) if t[3] else None, size))
        elif t[0] == "r":
            kids.append(_Rad(_build(t[1], font, size, depth), _Text(t[2], font, size * 0.55) if t[2] else None, size))
        else:
            kids.append(_Par(_build(t[1], font, size, depth), size))
    return _Row(kids, size)


class MathPara(Flowable):
    """Qatorlarga bo'linadigan matn; kasr, aralash kasr, ildiz (ichma-ich) va cho'ziladigan qavslar chiziladi."""

    def __init__(self, text: str, font: str, size: float, leading: float, indent: float = 0,
                 space_before: float = 0, color: str = "#000000"):
        super().__init__()
        self.font, self.size, self.leading, self.indent = font, size, leading, indent
        self.spaceBefore, self.color = space_before, color
        self.items: list[_Box] = []                 # so'z/bo'shliq (_Text) yoki bo'linmas quti
        for t in parse(text):
            if t[0] == "t":
                for part in re.split(r"(\s+)", t[1]):
                    if part:
                        self.items.append(_Text(part, font, size))
            else:
                self.items.append(_build([t], font, size).kids[0])
        self.lines: list[list[_Box]] = []

    @staticmethod
    def _space(b: _Box) -> bool:
        return isinstance(b, _Text) and not b.t.strip()

    def wrap(self, aw, ah):
        width = aw - self.indent
        self.lines, cur, x = [], [], 0.0
        for b in self.items:
            if self._space(b):
                if cur:
                    cur.append(b)
                    x += b.w
                continue
            if cur and x + b.w > width:
                while cur and self._space(cur[-1]):
                    cur.pop()
                self.lines.append(cur)
                cur, x = [], 0.0
            cur.append(b)
            x += b.w
        if cur:
            self.lines.append(cur)
        self.metrics = []
        for ln in self.lines:
            asc = max([b.asc for b in ln] + [self.size * 0.78])
            desc = max([b.desc for b in ln] + [self.size * 0.22])
            lh = max(self.leading, asc + desc + 3.0)
            self.metrics.append((lh, asc, desc))
        self.width, self.height = aw, sum(m[0] for m in self.metrics)
        return aw, self.height

    def draw(self):
        c = self.canv
        c.setFillColor(self.color)
        c.setStrokeColor(self.color)
        y = self.height
        for ln, (lh, asc, desc) in zip(self.lines, self.metrics):
            base = y - (lh - asc - desc) / 2 - asc if lh > self.leading else y - self.size
            x = self.indent
            for b in ln:
                b.draw(c, x, base)
                x += b.w
            y -= lh


# ============================== 3. Sistema ==============================
_REL = re.compile(r"[=<>≤≥≠]")
_MW = re.compile(r"^[0-9A-Za-z()²³⁴√π+\-−·×/=<>≤≥≠.,;\[\]|]+$")


def _math_word(w: str) -> bool:
    if not _MW.match(w):
        return False
    letters = re.sub(r"[^A-Za-z]", "", w)
    return len(letters) <= 3 and w.lower().strip(".,;") != "va"


def _is_eq_line(line: str) -> bool:
    ln = re.sub(r"\[\[|\]\]|\|", " ", line).strip()
    return bool(ln) and bool(_REL.search(ln)) and len(ln) <= 80 and not re.search(r"[A-Za-z']{4,}", ln)


def lines_to_system(text: str) -> str:
    """Ketma-ket 2+ ta alohida qatordagi tenglama — AI sistemani «{{ }}» siz yozgan: avtomatik {{a; b}} qilinadi."""
    if not text or "\n" not in text or "{{" in text:
        return text
    lines = text.split("\n")
    out, i = [], 0
    while i < len(lines):
        j = i
        while j < len(lines) and _is_eq_line(lines[j]):
            j += 1
        if j - i >= 2:
            out.append("{{" + "; ".join(x.strip().rstrip(";,.") for x in lines[i:j]) + "}}")
            i = j
        else:
            out.append(lines[i])
            i += 1
    if not any("{{" in x for x in out):
        return text
    return " ".join(x.strip() for x in out if x.strip())


def auto_system(text: str) -> str:
    """Eski/oddiy yozuv: «… sistema …» matnida «tenglama va tenglama» (yoki vergul) yoki alohida qatorlardagi
    tenglamalar → {{tenglama; tenglama}}."""
    text = lines_to_system(text)
    if not text or "{{" in text or "sistema" not in text.lower():
        return text
    bits = re.split(r"(\s+va\s+|,\s+)", text)       # [matn, ajratuvchi, matn, ...]
    parts, seps = bits[0::2], bits[1::2]
    if len(parts) < 2:
        return text
    words = [p.split(" ") for p in parts]

    def tail(ws):
        k = len(ws)
        while k > 0 and _math_word(ws[k - 1]):
            k -= 1
        return k

    def head(ws):
        k = 0
        while k < len(ws) and _math_word(ws[k]):
            k += 1
        return k

    i = 0
    while i < len(parts) - 1:
        t0 = tail(words[i])
        first = " ".join(words[i][t0:])
        if not _REL.search(first):
            i += 1
            continue
        chain, j = [first], i + 1
        while j < len(parts):
            h = head(words[j])
            eq = " ".join(words[j][:h])
            if not _REL.search(eq):
                break
            chain.append(eq)
            if h < len(words[j]):
                break
            j += 1
        if len(chain) < 2:
            i += 1
            continue
        last = i + len(chain) - 1
        h = head(words[last])
        end_eq = chain[-1]
        punct = end_eq[-1] if end_eq[-1:] in ".;" else ""
        chain = [c.rstrip(".,;") for c in chain]
        pre = " ".join(words[i][:t0])
        rest = " ".join(words[last][h:])
        merged = (pre + " " if pre else "") + "{{" + "; ".join(chain) + "}}" + punct + (" " + rest if rest else "")
        parts[i:last + 1] = [merged]
        words[i:last + 1] = [merged.split(" ")]
        del seps[i:last]
        i += 1
    out = parts[0]
    for sep, p in zip(seps, parts[1:]):
        out += sep + p
    return out
