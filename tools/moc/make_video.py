# -*- coding: utf-8 -*-
"""ELNUR EDU — MOC video yechim yig'uvchi (bitta bosish).

Nima qiladi: manifest.json dagi har bir kadr uchun o'zbek neyron ovozi (edge-tts) yaratadi, kadrni ovoz uzunligicha
ffmpeg bilan videoga aylantiradi, hammasini bitta MP4 qiladi va YouTube uchun bo'lim vaqtlarini (chapters.txt)
hamda botga beriladigan savol -> soniya xaritasini (savol_xaritasi.json) yozadi.

Ishga tushirish (PowerShell, shu papkada):
    python make_video.py --test        # faqat kirish + 1-savol (sinov)
    python make_video.py               # hammasi
Qo'shimcha: --voice uz-UZ-MadinaNeural   --rate -5%   --force (ovozni qayta yaratish)   --fake-audio (ovozsiz tekshiruv)
"""
import argparse, asyncio, json, subprocess, sys, shutil, pathlib

HERE = pathlib.Path(__file__).resolve().parent


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print("XATO:", " ".join(map(str, cmd[:4])), "...\n", r.stderr[-1500:])
        sys.exit(1)
    return r.stdout


def dur(path):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)])
    return float(out.strip())


async def tts_one(text, voice, rate, path):
    import edge_tts
    last = None
    for _ in range(4):
        try:
            await edge_tts.Communicate(text, voice, rate=rate).save(str(path))
            if path.exists() and path.stat().st_size > 1000:
                return
        except Exception as e:  # tarmoq xatosi — qayta urinib ko'ramiz
            last = e
            await asyncio.sleep(2)
    raise RuntimeError(f"Ovoz yaratilmadi: {last}")


def fmt(t):
    t = int(t); h, m, s = t // 3600, (t % 3600) // 60, t % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true"); ap.add_argument("--voice", default="uz-UZ-SardorNeural")
    ap.add_argument("--rate", default="-5%"); ap.add_argument("--force", action="store_true")
    ap.add_argument("--fake-audio", action="store_true"); ap.add_argument("--out", default="")
    a = ap.parse_args()
    for exe in ("ffmpeg", "ffprobe"):
        if not shutil.which(exe):
            sys.exit(f"{exe} topilmadi. O'rnatish: winget install Gyan.FFmpeg  (so'ng PowerShell'ni qayta oching)")
    man = json.loads((HERE / "manifest.json").read_text(encoding="utf-8"))
    frames = man["frames"]
    if a.test:
        first_q = next(f["q"] for f in frames if f["q"] > 0)
        frames = [f for f in frames if f["q"] in (0, first_q)]
    adir = HERE / ("audio_test" if a.test else "audio"); adir.mkdir(exist_ok=True)
    cdir = HERE / ("clips_test" if a.test else "clips"); cdir.mkdir(exist_ok=True)
    out = pathlib.Path(a.out) if a.out else HERE / ("yechim_test.mp4" if a.test else "yechim.mp4")

    async def make_all():
        for i, f in enumerate(frames):
            p = adir / f"{i:03d}.mp3"
            if a.fake_audio:
                if not p.exists():
                    run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", "3", "-c:a", "libmp3lame", str(p)])
            elif a.force or not p.exists():
                print(f"ovoz {i + 1}/{len(frames)}", end="\r")
                await tts_one(f["text"], a.voice, a.rate, p)
    asyncio.run(make_all())
    print("\novoz tayyor. Kadrlar yig'ilmoqda...")

    t = 0.0; timeline = []; lst = []
    for i, f in enumerate(frames):
        ap_ = adir / f"{i:03d}.mp3"; d = max(dur(ap_) + 0.7, float(f.get("hold", 5)))
        clip = cdir / f"{i:03d}.mp4"
        run(["ffmpeg", "-y", "-loop", "1", "-framerate", "25", "-i", str(HERE / f["file"]), "-i", str(ap_),
             "-af", "apad", "-t", f"{d:.2f}", "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
             "-r", "25", "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2", str(clip)])
        timeline.append((t, f)); t += d
        lst.append(f"file '{clip.as_posix()}'")
    (HERE / "list.txt").write_text("\n".join(lst), encoding="utf-8")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(HERE / "list.txt"), "-c", "copy", str(out)])

    chap = [(tt, f["chapter"]) for tt, f in timeline if f.get("chapter")]
    sfx = "_test" if a.test else ""
    (HERE / f"chapters{sfx}.txt").write_text("\n".join(f"{fmt(tt)} {name}" for tt, name in chap) + "\n", encoding="utf-8")
    qmap = {}
    for tt, f in timeline:
        if f["kind"] == "question" and f["q"] > 0:
            qmap[str(f["q"])] = int(tt)
            if f["q"] == 33:
                qmap["34"] = int(tt); qmap["35"] = int(tt)
    (HERE / f"savol_xaritasi{sfx}.json").write_text(json.dumps({"q": qmap}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nTAYYOR: {out}  ({fmt(t)})")
    print(f"YouTube bo'limlari: chapters{sfx}.txt   |   Botga: savol_xaritasi{sfx}.json")


if __name__ == "__main__":
    main()
