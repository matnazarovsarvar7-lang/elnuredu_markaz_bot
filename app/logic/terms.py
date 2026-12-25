"""Shartlar va rozilik: bitta matn botda ham, saytda ham shu yerdan chiqadi.

Matn kod haqiqatda yig'adigan ma'lumotga mos bo'lishi shart: yangi ma'lumot so'raladigan bo'lsa, avval shu ro'yxatga qo'shiladi va
VERSION oshiriladi (shunda hammadan bir marta qayta so'raladi).
Saqlash: Setting `rozi:<tg>` = {v, at, yosh: katta | vasiy, joy: bot | sayt}. /ochir bilan o'chadi.
"""
from __future__ import annotations

from datetime import datetime

from app.db.models import Setting

VERSION = 1
UPDATED = "25.12.2026"
AGES = {"katta": "18 yoshga to'lgan", "vasiy": "18 yoshga to'lmagan, ota-onasi yoki vasiysi rozi"}

# (ma'lumot, nima uchun)
DATA = [
    ("Ism va familiya", "Kabinet, imtihon ro'yxati va sertifikatga yozish uchun."),
    ("Telefon raqami", "Siz bilan bog'lanish, bir kishi imtihonga ikki marta yozilmasligi va markaz o'quvchisini tanish uchun."),
    ("Telegram ID va Telegramdagi ism", "Saytga parolsiz kirish, natija va eslatmalarni aynan sizga yuborish uchun."),
    ("Maqsad, test va vazifa javoblari, natijalar", "O'zlashtirish foizini hisoblash, xatolarni tahlil qilish, takrorlash va keyingi mavzuni ochish uchun."),
    ("Maktab va sinf, o'qituvchilarda malaka toifasi", "Faqat ayrim imtihon va olimpiadalarda so'raladi: toifaga ajratish va natijani izohlash uchun."),
    ("To'lov cheki rasmi", "Faqat pullik imtihonda: to'lovni tasdiqlash uchun."),
    ("Yozma ish rasmlari", "Faqat yozma qismli imtihonda: ustoz tekshirishi uchun."),
    ("Rasmingiz", "Faqat o'zingiz yuborsangiz: sertifikatga qo'yish uchun."),
    ("Siz yozgan savol, kamchilik, taklif va kurs arizasi", "Savolga javob berish, darslarni tuzatish va ariza bo'yicha qo'ng'iroq qilish uchun."),
    ("Sizni taklif qilgan do'stingiz", "Faqat do'st havolasi bilan kirsangiz: taklif mukofotini hisoblash uchun."),
]
SECTIONS = [
    ("Kim ko'radi", [
        "Natijalaringizni o'zingiz va markazning tegishli xodimlari ko'radi. To'lov chekini to'lovga javobgar xodim ko'radi.",
        "Olimpiadaga ustoz orqali yozilsangiz, o'sha ustoz ismingiz va o'rningizni ko'radi.",
        "Imtihonda eng yaxshi natija ko'rsatganlar ro'yxati markaz kanaliga chiqishi mumkin. Unda ism, familiyaning bosh harfi va natija yoziladi.",
        "Sertifikat raqami yoki QR kodi bor odam uning haqiqiyligini, egasining ismi va natijasini ko'ra oladi.",
        "Ota-onangizga yoki boshqa odamga natija havolasini faqat o'zingiz yuborasiz.",
        "Ma'lumotingiz sotilmaydi va reklama uchun boshqalarga berilmaydi.",
    ]),
    ("Qayerda saqlanadi", [
        "Ma'lumot markaz serverida saqlanadi. Bot Telegramda ishlaydi, shuning uchun yozganlaringiz va rasmlaringiz Telegram orqali o'tadi.",
        "Video darslar YouTube orqali ko'rsatiladi. Saytga kirganingizni eslab qolish uchun brauzerda 30 kunlik belgi (cookie) saqlanadi.",
    ]),
    ("Qanday xabarlar keladi", [
        "Imtihon eslatmasi, natija va siz so'ragan ma'lumotlar.",
        "Mavzularni takrorlash eslatmasi, 3 kunda ko'pi bilan bir marta. O'chirish: /eslatma.",
        "Kursga ariza qoldirsangiz, yangi kurslar haqida ham xabar kelishi mumkin. O'chirish: /reklama_off.",
    ]),
    ("Ma'lumotni o'chirish", [
        "Botda /ochir buyrug'i yoki saytdagi Profil sahifasi orqali istalgan vaqtda o'chirasiz. Profil, maqsad, rasm, mavzu natijalari, Nur, kurs arizasidagi ism va raqam hamda shu rozilik o'chadi.",
        "Imtihon natijalari, sertifikatlar va to'lov yozuvlari markazda qoladi. Ularni o'chirish uchun markaz administratoriga murojaat qiling.",
    ]),
    ("18 yoshga to'lmaganlar", [
        "18 yoshga to'lmagan bo'lsangiz, shu shartlarni ota-onangiz yoki vasiyingiz bilan birga o'qing. Faqat ular rozi bo'lsa davom eting.",
        "Ota-ona farzandining ma'lumotini o'chirishni so'rab, markazga murojaat qilishi mumkin.",
    ]),
    ("Foydalanish qoidalari", [
        "Ism va raqamingizni to'g'ri yozing, testni o'zingiz ishlang.",
        "Dars, video va savollarni markaz ruxsatisiz ko'chirib tarqatmang.",
        "Bu yerdagi foiz, ball va daraja tayyorgarlik uchun. Rasmiy natijani faqat davlat imtihoni beradi.",
    ]),
    ("Shartlar o'zgarsa", ["Yangi ma'lumot so'raladigan bo'lsa yoki maqsadi o'zgarsa, roziligingizni qaytadan so'raymiz."]),
]


def key(tg: int) -> str:
    return f"rozi:{tg}"


async def get(s, tg: int) -> dict | None:
    """Amaldagi shartlarga berilgan rozilik (eskisiga berilgani hisobga olinmaydi)."""
    row = await s.get(Setting, key(tg))
    v = row.value if row else None
    return v if isinstance(v, dict) and v.get("v") == VERSION and v.get("yosh") in AGES else None


async def agree(s, tg: int, yosh: str, joy: str) -> None:
    if yosh not in AGES:
        raise ValueError(yosh)
    if await get(s, tg):
        return
    val = {"v": VERSION, "at": datetime.now().isoformat(timespec="seconds"), "yosh": yosh, "joy": joy}
    row = await s.get(Setting, key(tg))
    if row:
        row.value = val
    else:
        s.add(Setting(key=key(tg), value=val))


def full_text() -> str:
    """Botdagi to'liq matn (bitta xabarga sig'adi)."""
    out = ["📄 <b>Shartlar va shaxsiy ma'lumotlar</b>", "<b>Qanday ma'lumot olinadi va nima uchun</b>\n" + "\n".join(f"• <b>{a}.</b> {b}" for a, b in DATA)]
    out += [f"<b>{t}</b>\n" + "\n".join("• " + x for x in l) for t, l in SECTIONS]
    return "\n\n".join(out)
