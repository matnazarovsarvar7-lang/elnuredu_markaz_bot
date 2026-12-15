"""Nazorat varaqlari: har o'quvchi uchun alohida PDF adminga."""
from datetime import date


async def test_print_pack_sends_one_pdf_per_student(monkeypatch):
    from app.bot import tests_flow as TFL

    class Bot:
        def __init__(self): self.docs, self.groups = [], []
        async def send_document(self, chat, doc, **kw): self.docs.append((chat, getattr(doc, "filename", None), kw.get("caption")))
        async def send_media_group(self, chat, media): self.groups.append([m.media.filename for m in media])

    bot = Bot()
    packs = [(f"Ali Vali {i}", b"%PDF") for i in range(1, 14)]            # 13 o'quvchi → albom 10 + 3
    await TFL.send_print_pack(bot, 7, packs, "9-guruh (A)", date(2026, 12, 15), 5, b"%PDF", "cap")
    assert [len(g) for g in bot.groups] == [10, 3]
    assert bot.groups[0][0] == "01_Ali_Vali_1_9-guruh_A_15.12_T5.pdf"
    assert len(bot.docs) == 1 and bot.docs[0][1].endswith("javob_varaqlari.pdf") and bot.docs[0][2] == "cap"
