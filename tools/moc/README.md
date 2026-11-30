# MOC konveyeri (original MOC → aralashtirilgan variantlar, yechim PDF, video paketi)

Faqat kod. Savollar va yechimlar (data/*.py), chizmalar va natijalar repoga qo'yilmaydi.

- `build.py` — `data/<id>.py` (savol + yechim matni, LaTeX) → savollar PDF, yechim PDF, bot uchun spetsifikatsiya/kalit, video kadrlari (1920×1080) va `manifest.json`.
- `make_video.py` — foydalanuvchi kompyuterida: manifest + edge-tts (uz-UZ) + ffmpeg → MP4, `chapters.txt`, `savol_xaritasi.json`.
- `extract_key.py` — original PDF'dagi sariq belgili rasmiy kalitni ajratadi (PyMuPDF).

Ishga tushirish (xelatex, pdftoppm, ffmpeg, PyMuPDF, sympy kerak):
`python3 build.py o1_d "28.11.2026 · 1-smena" out/orig1 --seed 11 --say "yigirma sakkizinchi noyabr, birinchi smena"`

Botga ulash: `savol_xaritasi.json` ni «📘 Yechimlar» oqimida yuboring (app/bot/cabinet.py), havola — oddiy YouTube havolasi.
