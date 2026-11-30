# -*- coding: utf-8 -*-
"""MOC konveyeri: data/<id>.py (savollar + yechimlar) -> aralashtirilgan variantlar, kalit, spetsifikatsiya,
savollar PDF, yechim PDF, video kadrlari + manifest.

Ishlatish:  python3 build.py o1_d "28.11.2026 · 1-smena" out/orig1 --seed 11
"""
import sys, re, json, random, subprocess, shutil, pathlib, importlib, copy, argparse

LET = "ABCDEF"
SAY_TITLE = ""
NAVY, GOLD, CREAM = "0E2A47", "E9A23B", "F6F1E7"
HERE = pathlib.Path(__file__).parent

# ---------- ochiq savollar javobi: dikt uchun og'zaki ko'rinish ----------
OPEN_SPOKEN = {
    36: ("uch", "yetti"), 37: ("oltita", "nol"), 38: ("minus o'n", "olti ildiz ikki"),
    39: ("o'ttiz ikki ildiz uch bo'lingan to'qqizga", "to'rt ildiz yetti bo'lingan uchga"),
    40: ("nol butun yigirma besh yuzdan", "o'n bir pi bo'lingan qirq sakkizga"),
    41: ("olti butun yigirma besh yuzdan", "nol butun besh o'ndan"),
    42: ("to'rt ildiz bir yuz o'n bir bo'lingan uchga", "sakkiz ildiz uch"),
    43: ("bir yuz sakson bo'lingan yetti gradus", "nol butun ikki o'ndan"),
    44: ("ildiz besh bo'lingan beshga", "bir yuz oltmish ikki"),
    45: ("o'ttiz to'qqizdan o'ttiz besh", "o'n oltidan yigirma uch"),
}


ORD_U = ["", "birinchi", "ikkinchi", "uchinchi", "to'rtinchi", "beshinchi", "oltinchi", "yettinchi", "sakkizinchi", "to'qqizinchi"]
CARD_T = {1: "o'n", 2: "yigirma", 3: "o'ttiz", 4: "qirq"}
ORD_T = {1: "o'ninchi", 2: "yigirmanchi", 3: "o'ttizinchi", 4: "qirqinchi"}


def ordinal(n):
    t, u = divmod(n, 10)
    if t == 0:
        return ORD_U[u]
    return ORD_T[t] if u == 0 else CARD_T[t] + " " + ORD_U[u]


def vis_len(s):
    return len(re.sub(r"\\[a-zA-Z]+|[${}^_\\]", "", s))


def strip_answer(say):
    """Dikt matnidan oxiridagi «Javob: X.» ni olib tashlaydi (harf aralashtirilgani uchun)."""
    return re.sub(r"\s*Javob:[^.]*\.?\s*$", "", say).strip()


# ---------- aralashtirish ----------
def shuffle(Q, seed):
    best = None
    for attempt in range(400):
        rng = random.Random(seed * 1000 + attempt)
        pool_perm = list(range(6)); rng.shuffle(pool_perm)
        out, counts = [], {c: 0 for c in LET}
        for q in Q:
            q = copy.deepcopy(q)
            if q["kind"] == "t":
                perm = list(range(4)); rng.shuffle(perm)
                orig_idx = LET.index(q["key"])
                q["opts_new"] = [q["opts"][i] for i in perm]
                q["key_new"] = LET[perm.index(orig_idx)]
                q["perm"] = perm
            elif q["kind"] == "m":
                perm = pool_perm
                orig_idx = LET.index(q["key"])
                q["opts_new"] = [q["opts"][i] for i in perm]
                q["key_new"] = LET[perm.index(orig_idx)]
                q["perm"] = perm
            if q["kind"] in ("t", "m"):
                counts[q["key_new"]] += 1
            out.append(q)
        c4 = [counts[c] for c in "ABCD"]
        spread = max(c4) - min(c4)
        same = sum(1 for q in out if q["kind"] == "t" and q["key_new"] == q["key"])
        score = (spread, same)
        if best is None or score < best[0]:
            best = (score, out)
        if spread <= 2 and same <= 7:
            break
    return best[1]


# ---------- LaTeX yordamchilar ----------
def esc_text(s):
    return s  # matn allaqachon LaTeX (faqat $...$ ichida maxsus belgilar)


def opts_block(opts, letters=None, force_col=None):
    n = len(opts)
    letters = letters or LET[:n]
    short = max(vis_len(o) for o in opts) <= 16 and not any("dfrac" in o for o in opts)
    lines = []
    if short and n == 4:
        cells = " & ".join(f"{letters[i]}) {opts[i]}" for i in range(4))
        return r"\par\smallskip\noindent\begin{tabular}{@{}p{0.22\textwidth}p{0.22\textwidth}p{0.22\textwidth}p{0.22\textwidth}}" + cells + r"\end{tabular}\par"
    for i, o in enumerate(opts):
        lines.append(f"{letters[i]}) {o}\\\\")
    return r"\par\smallskip\noindent\begin{tabular}{@{}l}" + "".join(lines) + r"\end{tabular}\par"


def fig_tex(q, h="4.2cm"):
    if not q.get("fig"):
        return ""
    return r"\begin{center}\includegraphics[height=%s]{%s}\end{center}" % (h, (HERE / "figs" / q["fig"]).as_posix())


PREAMBLE_COMMON = r"""
\usepackage{fontspec,unicode-math,xcolor,amsmath,graphicx,array,needspace,fancyhdr,enumitem,tikz}
\setmainfont{Inter}[Scale=0.92]
\setmathfont{Latin Modern Math}
\newfontfamily\headfont{Liberation Serif}
\definecolor{navy}{HTML}{%s}
\definecolor{gold}{HTML}{%s}
\definecolor{cream}{HTML}{%s}
\setlength{\parindent}{0pt}
\raggedright
""" % (NAVY, GOLD, CREAM)


# ---------- savollar PDF ----------
def questions_tex(Q, title, brand_sub):
    t = r"""\documentclass[11pt]{article}
\usepackage[a4paper,margin=18mm,top=24mm,bottom=20mm]{geometry}
""" + PREAMBLE_COMMON + r"""
\pagestyle{fancy}\fancyhf{}
\renewcommand{\headrulewidth}{0.6pt}\renewcommand{\headrule}{\hbox to\headwidth{\color{gold}\leaders\hrule height \headrulewidth\hfill}}
\fancyhead[L]{\headfont\bfseries\color{navy} ELNUR EDU}
\fancyhead[R]{\small Milliy sertifikat · Matematika · %s}
\fancyfoot[C]{\small\thepage}
\begin{document}
\begin{center}
{\headfont\bfseries\fontsize{19}{24}\selectfont\color{navy} MILLIY SERTIFIKAT · MATEMATIKA}\\[3pt]
{\large %s}\\[2pt]
{\small Imtihonda tushgan (original) savollar · javob variantlari tartibi o'zgartirilgan}
\end{center}
\medskip
""" % (brand_sub, title)
    pre_done = False
    for q in Q:
        n = q["n"]
        if q["kind"] == "t":
            t += r"\needspace{6\baselineskip}" + f"\\textbf{{{n}.}} {q['text']}" + fig_tex(q) + opts_block(q["opts_new"]) + r"\bigskip" + "\n"
        elif q["kind"] == "m":
            if not pre_done:
                pre_done = True
                t += (r"\needspace{14\baselineskip}\noindent\fbox{\parbox{0.96\textwidth}{\itshape " + q["preamble"] + r"}}\par\smallskip" + "\n"
                      r"\noindent\begin{minipage}[t]{0.62\textwidth}" + "\n")
                for qq in Q:
                    if qq["kind"] == "m":
                        t += f"\\textbf{{{qq['n']}.}} {qq['text']}\\par\\medskip\n"
                t += r"\end{minipage}\hfill\begin{minipage}[t]{0.32\textwidth}" + "\n"
                for i, o in enumerate(q["opts_new"]):
                    t += f"{LET[i]}) {o}\\\\[4pt]\n"
                t += r"\end{minipage}\par\bigskip" + "\n"
        else:
            t += r"\needspace{9\baselineskip}" + f"\\textbf{{{n}.}} {q['text']}" + fig_tex(q, "4.6cm") + "\n\\begin{itemize}[label={},leftmargin=1.2em,itemsep=4pt]\n"
            for i, (pt, _) in enumerate(q["parts"]):
                lab = "ab"[i]
                t += f"\\item {lab}) {pt}\\par\\smallskip\\hspace{{1.5em}}Javob: {lab}) \\rule[-2pt]{{6cm}}{{0.4pt}}\n"
            t += "\\end{itemize}\n{\\small\\itshape Diqqat! Javoblaringizni javoblar varag'iga ko'chirib yozing.}\\bigskip\n"
    t += r"\end{document}"
    return t


# ---------- yechim PDF ----------
def solutions_tex(Q, title, brand_sub):
    t = r"""\documentclass[11pt]{article}
\usepackage[a4paper,margin=18mm,top=24mm,bottom=20mm]{geometry}
""" + PREAMBLE_COMMON + r"""
\usepackage[most]{tcolorbox}
\pagestyle{fancy}\fancyhf{}
\renewcommand{\headrulewidth}{0.6pt}\renewcommand{\headrule}{\hbox to\headwidth{\color{gold}\leaders\hrule height \headrulewidth\hfill}}
\fancyhead[L]{\headfont\bfseries\color{navy} ELNUR EDU}
\fancyhead[R]{\small Yechimlar · %s}
\fancyfoot[C]{\small\thepage}
\newtcolorbox{ans}{colback=gold!18,colframe=gold,boxrule=0.8pt,arc=2pt,left=6pt,right=6pt,top=3pt,bottom=3pt}
\newtcolorbox{rul}{colback=navy!6,colframe=navy!40,boxrule=0.5pt,arc=2pt,left=6pt,right=6pt,top=2pt,bottom=2pt}
\begin{document}
\begin{center}
{\headfont\bfseries\fontsize{19}{24}\selectfont\color{navy} MILLIY SERTIFIKAT · MATEMATIKA}\\[3pt]
{\large Yechimlar: %s}\\[2pt]
{\small Har savol: javob · qadamma-qadam yechim · qoida · tipik xato}
\end{center}
\medskip
""" % (brand_sub, title)
    for q in Q:
        n = q["n"]
        t += r"\needspace{12\baselineskip}" + "\n"
        t += (f"{{\\headfont\\bfseries\\large\\color{{navy}} {n}-savol}} \\hfill {{\\small\\color{{gray}} Mavzu: {q['topic']} · {q['level']}}}\\par\\smallskip\n"
              f"\\textit{{{q['text']}}}" + fig_tex(q, "3.2cm") + "\n")
        if q["kind"] == "t":
            letter = q["key_new"]; val = q["opts_new"][LET.index(letter)]
            t += f"\\begin{{ans}}\\textbf{{Javob: {letter})}}\\ {val}\\end{{ans}}\n"
        elif q["kind"] == "m":
            letter = q["key_new"]; val = q["opts_new"][LET.index(letter)]
            t += f"\\begin{{ans}}\\textbf{{Javob: {letter})}}\\ {val}\\end{{ans}}\n"
        else:
            ans = "; ".join(f"\\textbf{{{'ab'[i]})}}\\ ${a}$" for i, (_, a) in enumerate(q["parts"]))
            t += f"\\begin{{ans}}\\textbf{{Javob:}} {ans}\\end{{ans}}\n"
        if q["kind"] == "o":
            t += "\\par\\smallskip" + "".join(f"\\textit{{{'ab'[i]})}} {pt}\\par\n" for i, (pt, _) in enumerate(q["parts"]))
        t += "\\textbf{Yechim:}\\par\\begin{enumerate}[leftmargin=1.6em,itemsep=2pt,topsep=2pt]\n"
        for s_ in q["steps"]:
            t += f"\\item {s_}\n"
        t += "\\end{enumerate}\n"
        t += f"\\begin{{rul}}\\textbf{{Qoida / formula:}} {q['rule']}\\end{{rul}}\\par\\smallskip\n"
        t += f"{{\\small\\textbf{{Tipik xato:}} {q['mistake']}}}\\par\\bigskip\\hrule\\bigskip\n"
    t += r"\end{document}"
    return t


# ---------- video kadrlari ----------
def frame_page(fid, head_right, body, fs=30):
    return (r"\newpage" + "\n" +
            r"\noindent\begin{tikzpicture}[remember picture,overlay]" "\n"
            r"\node[anchor=north west,xshift=1in,yshift=-0.55in,text=gold] at (current page.north west) {\headfont\bfseries\fontsize{30}{36}\selectfont ELNUR EDU};" "\n"
            r"\node[anchor=north east,xshift=-1in,yshift=-0.62in,text=cream!70!navy] at (current page.north east) {\fontsize{22}{28}\selectfont " + head_right + r"};" "\n"
            r"\draw[gold,line width=1.4pt] ([xshift=1in,yshift=-1.05in]current page.north west) -- ([xshift=-1in,yshift=-1.05in]current page.north east);" "\n"
            r"\node[anchor=south west,xshift=1in,yshift=0.3in,text=navy] at (current page.south west) {\tiny FRM" + fid + r"};" "\n"
            r"\end{tikzpicture}" "\n"
            r"\vspace*{0.35in}" "\n"
            r"{\fontsize{%d}{%d}\selectfont " % (fs, int(fs * 1.32)) + body + "}\n")


def frames_tex(Q, title, fsmap):
    t = r"""\documentclass{article}
\usepackage[paperwidth=20in,paperheight=11.25in,margin=1in,top=1.35in,bottom=0.6in]{geometry}
""" + PREAMBLE_COMMON + r"""
\pagecolor{navy}\color{cream}
\pagestyle{empty}
\begin{document}
"""
    frames = []   # (fid, say, min_hold, qn, kind)
    first = True

    def add(fid, head_right, body, say, hold, qn, kind, default_fs=44, chapter=None):
        nonlocal t, first
        fs = fsmap.get(fid, default_fs)
        page = frame_page(fid, head_right, body, fs)
        if first:
            page = page.replace(r"\newpage" + "\n", "", 1); first = False
        t += page
        frames.append(dict(id=fid, say=say, hold=hold, q=qn, kind=kind, fs=fs, chapter=chapter))

    # kirish
    add("intro", "Milliy sertifikat · Matematika",
        r"\vspace*{1.2in}{\headfont\bfseries\fontsize{84}{98}\selectfont\color{gold} Milliy sertifikat · Matematika}\par\vspace{0.3in}"
        r"{\fontsize{44}{56}\selectfont " + title + r"}\par\vspace{0.3in}{\fontsize{46}{56}\selectfont Savollarning video yechimi}",
        f"Assalomu alaykum! Bu ELNUR EDU. {SAY_TITLE}. Milliy sertifikat matematika imtihonida tushgan savollarning video yechimi. Har bir savolni birga, qadamma-qadam yechamiz.",
        6, 0, "intro", 30, chapter="Kirish")
    for q in Q:
        n = q["n"]
        hr = f"{n}-savol · {q['topic']}"
        # --- savol kadri
        figtxt = ""
        if q.get("fig"):
            figtxt = (r"\begin{minipage}[t]{0.40\textwidth}\centering\vspace{0pt}\includegraphics[width=\linewidth,height=6.6in,keepaspectratio]{" +
                      (HERE / "figs" / q["fig"]).as_posix() + r"}\end{minipage}")
        if q["kind"] in ("t", "m"):
            opts = q["opts_new"]
            ob = "".join(f"{{\\color{{gold}}\\bfseries {LET[i]})}}\\ {o}\\qquad " + (r"\par\medskip " if i % 2 == 1 else "") for i, o in enumerate(opts))
            if q["kind"] == "m":
                grp = [x for x in Q if x["kind"] == "m"]
                stem = r"{\itshape " + q["preamble"] + r"}\par\bigskip " + "".join(f"\\textbf{{{x['n']}.}} {x['text']}\\par\\medskip " for x in grp)
                stem += r"\bigskip " + "".join(f"{{\\color{{gold}}\\bfseries {LET[i]})}}\\ {o}\\qquad " + (r"\par\medskip " if i % 3 == 2 else "") for i, o in enumerate(opts))
                body = stem
                fs0 = 36
            else:
                body = (r"\begin{minipage}[t]{0.56\textwidth}\vspace{0pt}" if figtxt else r"\begin{minipage}[t]{\textwidth}\vspace{0pt}") + q["text"] + r"\par\bigskip " + ob + r"\end{minipage}" + (r"\hfill" + figtxt if figtxt else "")
                fs0 = 44
        else:
            parts = "".join(f"\\par\\medskip {{\\color{{gold}}\\bfseries {'ab'[i]})}}\\ {pt}" for i, (pt, _) in enumerate(q["parts"]))
            body = (r"\begin{minipage}[t]{0.56\textwidth}\vspace{0pt}" if figtxt else r"\begin{minipage}[t]{\textwidth}\vspace{0pt}") + q["text"] + parts + r"\end{minipage}" + (r"\hfill" + figtxt if figtxt else "")
            fs0 = 40
        if q["kind"] == "m" and n != 33:
            pass  # 33–35 uchun bitta umumiy savol kadri (33 da)
        else:
            qlabel = f"{n}–35-savollar" if q["kind"] == "m" else f"{n}-savol"
            say_q = (f"{ordinal(n)} savol. Mavzu: {q['topic']}. Savol va javob variantlari ekranda. Diqqat bilan o'qib chiqing." if q["kind"] != "m" else
                     "O'ttiz uchinchi, o'ttiz to'rtinchi va o'ttiz beshinchi savollar bitta piramida haqida. Shartni va variantlarni ekranda o'qing.")
            add(f"q{n}a", hr, body, say_q, 9, n, "question", fs0, chapter=(f"{n}-35-savollar · {q['topic']}" if q["kind"] == "m" else f"{n}-savol · {q['topic']}"))
        # --- yechim kadrlari
        steps = q["steps"]
        say = strip_answer(q["say"])
        sents = re.split(r"(?<=[.!?])\s+", say)
        total = sum(len(s) for s in steps)
        nfr = 1 if total <= 620 else 2
        if nfr == 1:
            groups = [(steps, sents)]
        else:
            acc = 0; k = len(steps)
            for i, s in enumerate(steps):
                acc += len(s)
                if acc >= total / 2:
                    k = i + 1; break
            k = max(1, min(k, len(steps) - 1))
            ss = max(1, round(len(sents) * k / len(steps)))
            groups = [(steps[:k], sents[:ss]), (steps[k:], sents[ss:])]
        for gi, (g, gs) in enumerate(groups):
            items = "".join(f"\\par\\medskip {{\\color{{gold}}\\bfseries {j + 1 + (len(groups[0][0]) if gi else 0)}.}}\\ {s}" for j, s in enumerate(g))
            body = (r"{\headfont\bfseries\color{gold}\fontsize{54}{64}\selectfont Yechim" + (f" ({gi + 1}/{len(groups)})" if len(groups) > 1 else "") + r"}" + items)
            add(f"q{n}s{gi}", hr, body, " ".join(gs), 5, n, "steps", 44)
        # --- javob kadri
        if q["kind"] in ("t", "m"):
            letter = q["key_new"]; val = q["opts_new"][LET.index(letter)]
            gold_box = r"{\headfont\bfseries\color{gold}\fontsize{80}{92}\selectfont Javob: " + f"{letter})" + r"}\ \ {\fontsize{80}{92}\selectfont " + val + "}"
            say_a = f"To'g'ri javob — {letter} variant."
        else:
            av = "\\qquad ".join(f"{{\\headfont\\bfseries\\color{{gold}}\\fontsize{{68}}{{80}}\\selectfont {'ab'[i]})}}\\ {{\\fontsize{{68}}{{80}}\\selectfont ${a}$}}" for i, (_, a) in enumerate(q["parts"]))
            gold_box = r"{\headfont\bfseries\color{gold}\fontsize{60}{72}\selectfont Javoblar}\par\medskip " + av
            sp = OPEN_SPOKEN.get(n, ("", ""))
            say_a = f"Javoblar. A qism: {sp[0]}. B qism: {sp[1]}."
        body = (gold_box + r"\par\vspace{0.35in}{\color{gold}\bfseries Qoida:} " + q["rule"] +
                r"\par\bigskip{\color{gold}\bfseries Tipik xato:} " + q["mistake"])
        add(f"q{n}z", hr, body, say_a, 6, n, "answer", 44)
    t += r"\end{document}"
    return t, frames


def compile_tex(tex, path, runs=1):
    path.write_text(tex, encoding="utf-8")
    for _ in range(runs):
        r = subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error", path.name], cwd=path.parent, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-3000:]); raise SystemExit("LaTeX xatosi: " + path.name)


def build_frames(Q, title, out):
    fsmap = {}
    for it in range(8):
        tex, frames = frames_tex(Q, title, fsmap)
        compile_tex(tex, out / "frames.tex", runs=2)
        n_pages = int(re.search(r"Pages:\s+(\d+)", subprocess.run(["pdfinfo", str(out / "frames.pdf")], capture_output=True, text=True).stdout).group(1))
        # har bir sahifadagi marker
        txt = subprocess.run(["pdftotext", "-layout", str(out / "frames.pdf"), "-"], capture_output=True, text=True).stdout.split("\f")
        pg = {}
        for i, p in enumerate(txt[:n_pages]):
            m = re.search(r"FRM(\S+)", p)
            if m: pg[m.group(1)] = i + 1
        over = []
        ids = [f["id"] for f in frames]
        for i, fid in enumerate(ids):
            nxt = pg.get(ids[i + 1], n_pages + 1) if i + 1 < len(ids) else n_pages + 1
            if fid not in pg or nxt - pg[fid] > 1:
                over.append(fid)
        if not over:
            break
        print("  toshib ketgan kadrlar:", over)
        for fid in over:
            cur = next(f["fs"] for f in frames if f["id"] == fid)
            fsmap[fid] = cur - 3
    return frames, n_pages


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("module"); ap.add_argument("title"); ap.add_argument("out")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--short", default="")
    ap.add_argument("--say", default="")
    a = ap.parse_args()
    sys.path.insert(0, str(HERE / "data"))
    global SAY_TITLE
    SAY_TITLE = a.say or a.title
    Q = importlib.import_module(a.module).Q
    out = pathlib.Path(a.out); out.mkdir(parents=True, exist_ok=True)
    Qs = shuffle(Q, a.seed)
    short = a.short or a.title
    # --- kalit va spetsifikatsiya
    key = "".join(q["key_new"] if q["kind"] in ("t", "m") else "." for q in Qs)
    spec = ("nom: Milliy sertifikat (matematika) — " + a.title + "\n1-32: Yopiq savollar | test 4 | 1\n"
            "33-35: Moslashtirish (A-F) | test 6 | 1\n36-45: Ochiq savollar (a, b) | yozma 2 | 1\nnatija: rasch 75\n"
            "daraja: 70 A+; 65 A; 60 B+; 55 B; 50 C+; 46 C; 0 Sertifikatsiz")
    topics = "; ".join(f"{(i[0]+1)}-{i[1]+1} {i[2]}" for i in topic_ranges(Qs))
    spec += "\nmavzu: " + topics
    (out / "spetsifikatsiya_bot.txt").write_text(spec + "\n", encoding="utf-8")
    (out / "kalit_bot.txt").write_text(key + "\n", encoding="utf-8")
    ser = [dict(n=q["n"], kind=q["kind"], topic=q["topic"], level=q["level"], key_old=q.get("key"), key_new=q.get("key_new"),
                perm=q.get("perm")) for q in Qs]
    (out / "kalit_xaritasi.json").write_text(json.dumps(ser, ensure_ascii=False, indent=1), encoding="utf-8")
    print("kalit:", key); print("harf soni:", {c: key.count(c) for c in "ABCDEF" if key.count(c)})
    work = out / "work"; work.mkdir(exist_ok=True)
    compile_tex(questions_tex(Qs, a.title, short), work / "savollar.tex")
    shutil.copy(work / "savollar.pdf", out / "savollar.pdf")
    compile_tex(solutions_tex(Qs, a.title, short), work / "yechim.tex", runs=2)
    shutil.copy(work / "yechim.pdf", out / "yechim.pdf")
    fr_dir = out / "video"; fr_dir.mkdir(exist_ok=True)
    frames, n = build_frames(Qs, a.title, fr_dir)
    # PNG kadrlar
    for f in fr_dir.glob("k_*.png"): f.unlink()
    subprocess.run(["pdftoppm", "-r", "96", "-png", str(fr_dir / "frames.pdf"), str(fr_dir / "k")], check=True)
    pngs = sorted(fr_dir.glob("k-*.png"))
    assert len(pngs) == len(frames), (len(pngs), len(frames))
    fdir = fr_dir / "kadrlar"; fdir.mkdir(exist_ok=True)
    for f in fdir.glob("*.png"): f.unlink()
    man = []
    for i, (p, f) in enumerate(zip(pngs, frames)):
        name = f"{i:03d}_{f['id']}.png"
        shutil.move(str(p), fdir / name)
        man.append(dict(file="kadrlar/" + name, text=f["say"], hold=f["hold"], q=f["q"], kind=f["kind"], chapter=f["chapter"]))
    (fr_dir / "manifest.json").write_text(json.dumps(dict(title=a.title, voice_default="uz-UZ-SardorNeural", frames=man), ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.copy(HERE / "make_video.py", fr_dir / "make_video.py")
    print("kadrlar:", len(man))


def topic_ranges(Qs):
    out = []; start = 0
    for i, q in enumerate(Qs):
        if i + 1 == len(Qs) or Qs[i + 1]["topic"] != q["topic"]:
            out.append((start, i, q["topic"])); start = i + 1
    return out


if __name__ == "__main__":
    main()
