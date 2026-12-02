"""⬅️ Orqaga: tahrirlanganda oldingi ekran saqlanadi, yangisiga tugma qo'shiladi, bosilganda tiklanadi."""
from aiogram.methods import EditMessageReplyMarkup, EditMessageText
from aiogram.types import InlineKeyboardButton as IB, InlineKeyboardMarkup as IM

from app.bot import nav


def kb(*t):
    return IM(inline_keyboard=[[IB(text=x, callback_data=f"x:{x}")] for x in t])


def edit(cid, mid, text, markup):
    return EditMessageText(chat_id=cid, message_id=mid, text=text, reply_markup=markup)


def last_text(m):
    return m.inline_keyboard[-1][0]


def test_first_screen_has_no_back_then_added_and_restored():
    nav._store.clear()
    nav.snapshot(1, 10, "Menyu", kb("A", "B"))
    m = edit(1, 10, "Karta", kb("Tahrirlash"))
    nav.prep(m)
    assert last_text(m.reply_markup).callback_data == "nav:b" and last_text(m.reply_markup).text == "⬅️ Orqaga"
    m2 = edit(1, 10, "Tahrir", kb("Ism"))
    nav.prep(m2)                                                    # ikki qadam
    text, markup = nav.restore(1, 10)
    assert text == "Karta" and markup.inline_keyboard[0][0].text == "Tahrirlash"
    assert markup.inline_keyboard[-1][0].callback_data == "nav:b"   # hali bitta qadam orqada Menyu bor
    text, markup = nav.restore(1, 10)
    assert text == "Menyu" and not any(b.callback_data == "nav:b" for r in markup.inline_keyboard for b in r)
    assert nav.restore(1, 10) is None


def test_no_back_when_screen_already_has_one_or_no_markup():
    nav._store.clear()
    nav.snapshot(1, 11, "Menyu", kb("A"))
    m = edit(1, 11, "Karta", IM(inline_keyboard=[[IB(text="⬅️ Kartaga qaytish", callback_data="st:1")]]))
    nav.prep(m)
    assert len(m.reply_markup.inline_keyboard) == 1                 # ikkilanmadi
    m2 = edit(1, 11, "Saqlandi ✅", None)
    nav.prep(m2)
    assert m2.reply_markup is None                                   # yakuniy xabarga tugma qo'shilmaydi


def test_same_text_or_markup_only_edit_is_same_screen():
    nav._store.clear()
    nav.snapshot(2, 5, "Tanlang", kb("A"))
    nav.prep(edit(2, 5, "Tanlang", kb("A ✅")))                      # belgilash — yangi ekran emas
    assert nav._store[(2, 5)]["stack"] == []
    m = EditMessageReplyMarkup(chat_id=2, message_id=5, reply_markup=kb("A ✅", "B"))
    nav.prep(m)
    assert nav._store[(2, 5)]["stack"] == [] and all(b.callback_data != "nav:b" for r in m.reply_markup.inline_keyboard for b in r)


def test_depth_limited_and_messages_independent():
    nav._store.clear()
    nav.snapshot(3, 1, "0", kb("a"))
    for i in range(1, 30):
        nav.prep(edit(3, 1, str(i), kb("a")))
    assert len(nav._store[(3, 1)]["stack"]) == nav.DEPTH
    assert nav.restore(3, 2) is None
