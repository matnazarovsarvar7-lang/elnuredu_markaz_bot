"""Ma'lumotlar bazasi jadvallari (1-bosqich)."""
from __future__ import annotations

from datetime import date, datetime, time

from sqlalchemy import (JSON, BigInteger, Boolean, Date, DateTime, Float, ForeignKey, Integer, String,
                        Text, Time, UniqueConstraint, func)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


ROLES = ("rahbar", "moliya", "admin", "oqituvchi", "yordamchi")


class Staff(Base):
    __tablename__ = "staff"
    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120), unique=True)
    phone: Mapped[str | None] = mapped_column(String(20), unique=True)  # noma'lum bo'lsa keyin kiritiladi
    tg_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    roles: Mapped[str] = mapped_column(String(120), default="")  # "rahbar,oqituvchi"
    current_role: Mapped[str | None] = mapped_column(String(20))
    pay_type: Mapped[str | None] = mapped_column(String(20))     # foiz | fiksal | ikkalasi
    percent: Mapped[int | None] = mapped_column(Integer)
    oklad: Mapped[int | None] = mapped_column(Integer)
    birth: Mapped[date | None] = mapped_column(Date)
    gender: Mapped[str | None] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    def role_list(self) -> list[str]:
        return [r for r in self.roles.split(",") if r]


class Group(Base):
    __tablename__ = "groups"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    subject: Mapped[str | None] = mapped_column(String(60))
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    assistant_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    delegated: Mapped[dict] = mapped_column(JSON, default=dict)  # {"attendance": true, ...}
    days: Mapped[str] = mapped_column(String(20), default="toq")  # toq | juft | har
    start_time: Mapped[time | None] = mapped_column(Time)
    end_time: Mapped[time | None] = mapped_column(Time)
    room: Mapped[str | None] = mapped_column(String(30))
    capacity: Mapped[int | None] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    teacher: Mapped[Staff | None] = relationship(foreign_keys=[teacher_id])


class Student(Base):
    __tablename__ = "students"
    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120))
    tier: Mapped[int] = mapped_column(Integer, default=2)        # 1=200k, 2=300k, 3=350k
    grade: Mapped[int | None] = mapped_column(Integer)
    birth: Mapped[date | None] = mapped_column(Date)
    gender: Mapped[str | None] = mapped_column(String(20))
    school: Mapped[str | None] = mapped_column(String(120))
    region: Mapped[str | None] = mapped_column(String(80))             # viloyat, tuman
    phone: Mapped[str | None] = mapped_column(String(20))
    tg_id: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(20), default="faol")  # faol | muzlatilgan | ketgan
    coins: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str | None] = mapped_column(String(60))
    opening_balance: Mapped[int | None] = mapped_column(Integer)   # eski tizimdagi balans (ma'lumot uchun)
    note: Mapped[str | None] = mapped_column(Text)
    consent_at: Mapped[datetime | None] = mapped_column(DateTime)
    bot_blocked_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    parents: Mapped[list["Parent"]] = relationship(secondary="student_parents", back_populates="children")
    enrollments: Mapped[list["Enrollment"]] = relationship(back_populates="student")


class Parent(Base):
    __tablename__ = "parents"
    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str | None] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(20), unique=True)
    tg_id: Mapped[int | None] = mapped_column(BigInteger)
    lang: Mapped[str] = mapped_column(String(20), default="uz")
    relation: Mapped[str | None] = mapped_column(String(20))        # ota | ona | vasiy | o'zi
    workplace: Mapped[str | None] = mapped_column(String(120))      # ish joyi / kasbi
    bot_blocked_at: Mapped[datetime | None] = mapped_column(DateTime)
    children: Mapped[list[Student]] = relationship(secondary="student_parents", back_populates="parents")


class StudentParent(Base):
    __tablename__ = "student_parents"
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"), primary_key=True)
    parent_id: Mapped[int] = mapped_column(ForeignKey("parents.id"), primary_key=True)


class Enrollment(Base):
    """O'quvchining bitta guruhdagi o'rni — har biri alohida to'lanadi."""
    __tablename__ = "enrollments"
    __table_args__ = (UniqueConstraint("student_id", "group_id", "join_date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"))
    join_date: Mapped[date] = mapped_column(Date)
    registered_at: Mapped[date] = mapped_column(Date)
    price_override: Mapped[int | None] = mapped_column(Integer)   # faqat istisno narx
    tier: Mapped[int | None] = mapped_column(Integer)             # 1/2/3 — narx toifadan (tarix bilan)
    discount_kind: Mapped[str] = mapped_column(String(20), default="none")
    discount_percent: Mapped[int] = mapped_column(Integer, default=0)
    discount_amount: Mapped[int | None] = mapped_column(Integer)   # chegirma summada (oyiga, so'm); bo'lsa foiz o'rniga
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    left_date: Mapped[date | None] = mapped_column(Date)
    leave_debt: Mapped[int | None] = mapped_column(Integer)              # ketishdagi qarz
    leave_debt_status: Mapped[str | None] = mapped_column(String(20))    # kutilmoqda | tolandi | kechirildi
    outcome: Mapped[str | None] = mapped_column(String(20))              # kutilmoqda | bitirdi | olmadi (kursni tugatish natijasi)
    outcome_file: Mapped[str | None] = mapped_column(String(250))        # sertifikat rasmi/PDF (Telegram file_id)
    outcome_at: Mapped[date | None] = mapped_column(Date)
    student: Mapped[Student] = relationship(back_populates="enrollments")
    group: Mapped[Group] = relationship()


class Lesson(Base):
    __tablename__ = "lessons"
    __table_args__ = (UniqueConstraint("group_id", "date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"))
    date: Mapped[date] = mapped_column(Date)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    homework_text: Mapped[str | None] = mapped_column(Text)
    no_homework_reason: Mapped[str | None] = mapped_column(String(200))
    homework_file_id: Mapped[str | None] = mapped_column(String(200))
    homework_files: Mapped[list | None] = mapped_column(JSON)   # [[photo|doc|video, file_id], ...] — bir nechta fayl
    homework_file_kind: Mapped[str | None] = mapped_column(String(20))   # photo | doc
    homework_at: Mapped[datetime | None] = mapped_column(DateTime)      # vazifa (yoki "yo'q") kiritilgan vaqt
    homework_parts: Mapped[list | None] = mapped_column(JSON)            # kichik guruhlarga alohida vazifalar
    homework_by: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)         # "Dars tugadi" bosilgan vaqt
    cancelled: Mapped[bool] = mapped_column(Boolean, default=False)
    cancel_reason: Mapped[str | None] = mapped_column(String(200))
    cancel_status: Mapped[str | None] = mapped_column(String(20))      # sorov | tasdiq | rad
    makeup_date: Mapped[date | None] = mapped_column(Date)             # bekor darsning o'rniga
    extra: Mapped[bool] = mapped_column(Boolean, default=False)        # qo'shimcha (o'rniga) dars
    makeup_penalized: Mapped[bool] = mapped_column(Boolean, default=False)


class Attendance(Base):
    __tablename__ = "attendance"
    __table_args__ = (UniqueConstraint("lesson_id", "enrollment_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    lesson_id: Mapped[int] = mapped_column(ForeignKey("lessons.id"))
    enrollment_id: Mapped[int] = mapped_column(ForeignKey("enrollments.id"))
    mark: Mapped[str | None] = mapped_column(String(20))       # k | l | y
    homework: Mapped[str | None] = mapped_column(String(20))   # done | part | none
    grade: Mapped[str | None] = mapped_column(String(20))
    absence_reason: Mapped[str | None] = mapped_column(String(120))
    absence_note: Mapped[str | None] = mapped_column(String(300))   # admin izohi (qo'ng'iroqdan keyin)
    left_at: Mapped[datetime | None] = mapped_column(DateTime)          # "dars tugadi, uyga chiqdi" xabari yuborilgan vaqt


class Payment(Base):
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    enrollment_id: Mapped[int] = mapped_column(ForeignKey("enrollments.id"))
    month: Mapped[str] = mapped_column(String(20))            # "2026-12"
    amount: Mapped[int] = mapped_column(Integer)
    method: Mapped[str] = mapped_column(String(20))           # naqd | karta | ijtimoiy
    status: Mapped[str] = mapped_column(String(20), default="tasdiq")  # kutilmoqda | tasdiq | rad
    paid_date: Mapped[date] = mapped_column(Date)
    receipt_file_id: Mapped[str | None] = mapped_column(String(200))
    receipt_hash: Mapped[str | None] = mapped_column(String(64))
    batch: Mapped[str | None] = mapped_column(String(36), index=True)  # bitta to'lov bir necha guruhga bo'linganda
    entered_by: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    confirmed_by: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    coins_given: Mapped[int] = mapped_column(Integer, default=0)
    void_of: Mapped[int | None] = mapped_column(Integer)              # bekor qilish yozuvi: asl yozuv id
    void_reason: Mapped[str | None] = mapped_column(String(300))       # bekor qilish sababi (so'rov / qaror)
    void_req_by: Mapped[int | None] = mapped_column(Integer)           # so'ragan xodim
    voided_at: Mapped[datetime | None] = mapped_column(DateTime)       # asl yozuv bekor qilingan vaqt
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class CoinTx(Base):
    __tablename__ = "coin_tx"
    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    amount: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))   # davomat | vazifa | tolov | bonus | qolda | market
    reason: Mapped[str] = mapped_column(String(200))
    by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class NurTx(Base):
    """Nur daftari (tashqi qatnashchilar): balans = yozuvlar yig'indisi. (tg_id, kind, ref) takrorlanmaydi."""
    __tablename__ = "nur_tx"
    __table_args__ = (UniqueConstraint("tg_id", "kind", "ref", name="uq_nur_once"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tg_id: Mapped[int] = mapped_column(BigInteger, index=True)
    amount: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))      # invite_by (taklif qiluvchi) | invite_to (taklif qilingan do'st) | spend (chegirma, manfiy)
    ref: Mapped[str] = mapped_column(String(40))       # do'stning tg_id si; spend — imtihon o'rni
    reason: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    role: Mapped[str | None] = mapped_column(String(20))
    action: Mapped[str] = mapped_column(String(60))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Task(Base):
    """Rahbar xodimga beradigan qo'shimcha vazifa."""
    __tablename__ = "tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    text: Mapped[str] = mapped_column(Text)
    due: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="ochiq")   # ochiq | bajarildi | bekor
    done_at: Mapped[datetime | None] = mapped_column(DateTime)
    done_note: Mapped[str | None] = mapped_column(Text)
    overdue_notified: Mapped[bool] = mapped_column(Boolean, default=False)
    file_id: Mapped[str | None] = mapped_column(String(200))
    file_kind: Mapped[str | None] = mapped_column(String(20))      # photo | doc
    done_file_id: Mapped[str | None] = mapped_column(String(200))
    done_file_kind: Mapped[str | None] = mapped_column(String(20))
    recurring_id: Mapped[int | None] = mapped_column(ForeignKey("recurring_tasks.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class RecurringTask(Base):
    """Takrorlanadigan vazifa: har hafta (kun) yoki har oy (sana)."""
    __tablename__ = "recurring_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    text: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(20))        # weekly | monthly
    day: Mapped[int] = mapped_column(Integer)           # haftada: 0=Du..6=Ya; oyda: 1..28
    due_days: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_created: Mapped[date | None] = mapped_column(Date)


class Lead(Base):
    """Botga yozgan yangi qiziquvchi (kursga yozilish arizasi)."""
    __tablename__ = "leads"
    id: Mapped[int] = mapped_column(primary_key=True)
    tg_id: Mapped[int | None] = mapped_column(BigInteger)
    phone: Mapped[str | None] = mapped_column(String(20))
    child_name: Mapped[str] = mapped_column(String(120))
    subject: Mapped[str | None] = mapped_column(String(60))
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="yangi")  # yangi | boglanildi | oquvchi | rad
    handled_by: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Exam(Base):
    """Haftalik nazorat. Bot oldindan rejalashtiradi; o'tkazilgach natijalar kiritiladi."""
    __tablename__ = "exams"
    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"))
    date: Mapped[date] = mapped_column(Date)
    week: Mapped[date] = mapped_column(Date)                      # haftaning dushanbasi
    slot: Mapped[int] = mapped_column(Integer, default=1)         # 1 yoki 2
    conductor_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    kind: Mapped[str | None] = mapped_column(String(20))          # internet | yozma | test
    max_score: Mapped[float | None] = mapped_column(Float)
    topic: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="reja")  # reja | otdi | otkazilmadi
    moved_note: Mapped[str | None] = mapped_column(String(200))
    monthly: Mapped[bool] = mapped_column(Boolean, default=False)
    test_id: Mapped[int | None] = mapped_column(Integer)
    done_at: Mapped[datetime | None] = mapped_column(DateTime)
    cert_done: Mapped[bool] = mapped_column(Boolean, default=False)   # sertifikatlar berib bo'lingan
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ExamResult(Base):
    __tablename__ = "exam_results"
    __table_args__ = (UniqueConstraint("exam_id", "enrollment_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"))
    enrollment_id: Mapped[int] = mapped_column(ForeignKey("enrollments.id"))
    score: Mapped[float | None] = mapped_column(Float)            # None = qatnashmadi
    percent: Mapped[float | None] = mapped_column(Float)
    answers: Mapped[str | None] = mapped_column(String(400))      # bot testi uchun
    topics: Mapped[dict | None] = mapped_column(JSON)             # {"Kasrlar": [to'g'ri, jami]} — mavzu tahlili
    coins_given: Mapped[int] = mapped_column(Integer, default=0)
    appeals: Mapped[int] = mapped_column(Integer, default=0)


class Appeal(Base):
    __tablename__ = "appeals"
    id: Mapped[int] = mapped_column(primary_key=True)
    result_id: Mapped[int] = mapped_column(ForeignKey("exam_results.id"))
    from_tg: Mapped[int] = mapped_column(BigInteger)
    question_no: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="yangi")  # yangi | qabul | rad
    reply: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class StaffLeave(Base):
    """Rahbar bergan ruxsat (shu kuni jarima yo'q, nazorat ko'chadi)."""
    __tablename__ = "staff_leaves"
    __table_args__ = (UniqueConstraint("staff_id", "date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    date: Mapped[date] = mapped_column(Date)
    reason: Mapped[str | None] = mapped_column(String(200))
    by_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))


class StaffPoint(Base):
    """Xodim bonus/jarima ballari (oylik hisob 2-bosqichda shundan foydalanadi)."""
    __tablename__ = "staff_points"
    id: Mapped[int] = mapped_column(primary_key=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    points: Mapped[int] = mapped_column(Integer)
    role: Mapped[str | None] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(String(200))
    date: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Test(Base):
    """Nazorat testi: o'qituvchi so'rovi -> rahbar yuklaydi -> o'qituvchi tasdiqlaydi -> varaqlar."""
    __tablename__ = "tests"
    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"))
    exam_id: Mapped[int | None] = mapped_column(ForeignKey("exams.id"))
    topic: Mapped[str] = mapped_column(String(200))
    n_questions: Mapped[int] = mapped_column(Integer, default=20)
    n_variants: Mapped[int] = mapped_column(Integer, default=4)
    common: Mapped[int] = mapped_column(Integer, default=0)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    photos: Mapped[list] = mapped_column(JSON, default=list)          # so'rov rasmlari (file_id)
    students: Mapped[list | None] = mapped_column(JSON)               # None = butun guruh; aks holda enrollment id lar
    status: Mapped[str] = mapped_column(String(20), default="sorov")  # sorov | korib | qaytarildi | tasdiq
    source: Mapped[str] = mapped_column(String(20), default="rahbar") # rahbar | oqituvchi
    version: Mapped[int] = mapped_column(Integer, default=0)
    requested_by: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    review_note: Mapped[str | None] = mapped_column(Text)
    printed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class TestQuestion(Base):
    __tablename__ = "test_questions"
    id: Mapped[int] = mapped_column(primary_key=True)
    test_id: Mapped[int] = mapped_column(ForeignKey("tests.id"))
    qid: Mapped[int] = mapped_column(Integer)
    variant: Mapped[str] = mapped_column(String(20))
    level: Mapped[str] = mapped_column(String(20))
    source: Mapped[str | None] = mapped_column(String(120))
    text: Mapped[str] = mapped_column(Text)
    options: Mapped[list] = mapped_column(JSON)
    answer: Mapped[str] = mapped_column(String(20))
    figure: Mapped[str | None] = mapped_column(Text)        # SVG chizma
    topic: Mapped[str | None] = mapped_column(String(120))  # mavzu (tip) — tahlil uchun


class TestPaper(Base):
    """Bitta o'quvchining varag'i: variant, tartib, kalit, javoblar."""
    __tablename__ = "test_papers"
    id: Mapped[int] = mapped_column(primary_key=True)
    test_id: Mapped[int] = mapped_column(ForeignKey("tests.id"))
    enrollment_id: Mapped[int] = mapped_column(ForeignKey("enrollments.id"))
    code: Mapped[str] = mapped_column(String(20))
    variant: Mapped[str] = mapped_column(String(20))
    qids: Mapped[list] = mapped_column(JSON)
    perms: Mapped[list] = mapped_column(JSON)
    key: Mapped[str] = mapped_column(String(100))
    answers: Mapped[str | None] = mapped_column(String(100))
    correct: Mapped[int | None] = mapped_column(Integer)
    absent: Mapped[bool] = mapped_column(Boolean, default=False)
    entered_by: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    scanned: Mapped[bool] = mapped_column(Boolean, default=False)
    unsure: Mapped[list | None] = mapped_column(JSON)          # skaner aniqlay olmagan savollar raqami (1 dan)
    via: Mapped[str | None] = mapped_column(String(10))         # online | None (qog'oz: skaner/qo'lda)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)   # online: boshlagan vaqt (mahalliy)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime)
    leaves: Mapped[int] = mapped_column(Integer, default=0)    # online: test paytida ilovadan chiqishlar soni
    draft: Mapped[str | None] = mapped_column(String(100))     # online: tugallanmagan javoblar (har belgilashda saqlanadi)


class Freeze(Base):
    """Muzlatish: bitta o'quvchi-guruh (enrollment_id) yoki butun guruh (group_id, masalan yozgi to'xtash)."""
    __tablename__ = "freezes"
    id: Mapped[int] = mapped_column(primary_key=True)
    enrollment_id: Mapped[int | None] = mapped_column(ForeignKey("enrollments.id"))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("groups.id"))
    start: Mapped[date] = mapped_column(Date)
    end: Mapped[date] = mapped_column(Date)
    reason: Mapped[str | None] = mapped_column(String(200))
    recalc: Mapped[str] = mapped_column(String(20), default="auto")   # auto | kutilmoqda | tasdiq | rad
    by_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class CashClose(Base):
    """Kunlik kassa yopish ("ko'r" usul): moliya sanagan naqdni kiritadi, bot faqat mos/farq deydi."""
    __tablename__ = "cash_closes"
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[date] = mapped_column(Date)
    expected: Mapped[int] = mapped_column(Integer)
    counted: Mapped[int] = mapped_column(Integer)
    diff: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20))        # boshlang | mos | farq
    decision: Mapped[str | None] = mapped_column(String(20))
    given: Mapped[int | None] = mapped_column(Integer)      # yopilganda rahbarga avtomatik topshirilgan summa
    by_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class KassaMove(Base):
    """Rahbar kassasi va kichik kassa harakatlari (kirim +, chiqim −): ochilish, tuzatish, kichik kassaga berish,
    egasi olgan pul, fondga ajratish. To'lov, topshirish, oylik va xarajatlar o'z jadvallaridan hisoblanadi."""
    __tablename__ = "kassa_moves"
    id: Mapped[int] = mapped_column(primary_key=True)
    kassa: Mapped[str] = mapped_column(String(20))                    # rahbar | kichik
    amount: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))                     # boshlang | tuzatish | kirim | chiqim | egasi | kichikka | fond
    note: Mapped[str | None] = mapped_column(String(300))
    by_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class CashHandover(Base):
    """Inkassatsiya: naqdni rahbarga yoki bankka topshirish."""
    __tablename__ = "cash_handovers"
    id: Mapped[int] = mapped_column(primary_key=True)
    amount: Mapped[int] = mapped_column(Integer)
    to_kind: Mapped[str] = mapped_column(String(20))         # rahbar | bank
    status: Mapped[str] = mapped_column(String(20), default="kutilmoqda")  # kutilmoqda | tasdiq | rad
    receipt_file_id: Mapped[str | None] = mapped_column(String(200))
    by_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    confirmed_by: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Product(Base):
    """Market sovg'asi."""
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    coins: Mapped[int] = mapped_column(Integer)
    cost: Mapped[int] = mapped_column(Integer, default=0)          # xarid narxi, so'm
    stock: Mapped[int] = mapped_column(Integer, default=0)
    photo_file_id: Mapped[str | None] = mapped_column(String(200))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    coins: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="band")   # band | tasdiq | rad | topshirildi
    from_tg: Mapped[int | None] = mapped_column(BigInteger)
    reason: Mapped[str | None] = mapped_column(String(200))
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime)


class StockCount(Base):
    """Oylik ombor sanog'i."""
    __tablename__ = "stock_counts"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    expected: Mapped[int] = mapped_column(Integer)
    counted: Mapped[int] = mapped_column(Integer)
    by_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())



class Expense(Base):
    """Xarajat: kichik kassadan (moliya, limit ichida) yoki asosiy kassadan (rahbar tasdig'i bilan)."""
    __tablename__ = "expenses"
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[date] = mapped_column(Date)
    category: Mapped[str] = mapped_column(String(40))
    amount: Mapped[int] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(300))
    method: Mapped[str] = mapped_column(String(20), default="naqd")    # naqd | karta | bank
    source: Mapped[str] = mapped_column(String(20), default="kichik")  # kichik | asosiy
    status: Mapped[str] = mapped_column(String(20), default="tasdiq") # kutilmoqda | tasdiq | rad
    receipt_file_id: Mapped[str | None] = mapped_column(String(200))
    by_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    void_of: Mapped[int | None] = mapped_column(Integer)              # bekor qilish yozuvi: asl yozuv id
    void_reason: Mapped[str | None] = mapped_column(String(300))       # bekor qilish sababi (so'rov / qaror)
    void_req_by: Mapped[int | None] = mapped_column(Integer)           # so'ragan xodim
    voided_at: Mapped[datetime | None] = mapped_column(DateTime)       # asl yozuv bekor qilingan vaqt
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Service(Base):
    """Pullik xizmat: kitob (omborli), printer (sahifa), boshqa."""
    __tablename__ = "services"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(20))                 # kitob | printer | boshqa
    price: Mapped[int] = mapped_column(Integer)                  # sotuv narxi (so'm)
    cost: Mapped[int] = mapped_column(Integer, default=0)        # tannarx (so'm)
    stock: Mapped[int | None] = mapped_column(Integer)           # kitob uchun
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class ServiceSale(Base):
    __tablename__ = "service_sales"
    id: Mapped[int] = mapped_column(primary_key=True)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"))
    qty: Mapped[int] = mapped_column(Integer, default=1)
    amount: Mapped[int] = mapped_column(Integer)
    profit: Mapped[int] = mapped_column(Integer, default=0)
    method: Mapped[str] = mapped_column(String(20), default="naqd")   # naqd | karta
    status: Mapped[str] = mapped_column(String(20), default="tasdiq") # tasdiq | bekor
    by_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    void_of: Mapped[int | None] = mapped_column(Integer)              # bekor qilish yozuvi: asl yozuv id
    void_reason: Mapped[str | None] = mapped_column(String(300))       # bekor qilish sababi (so'rov / qaror)
    void_req_by: Mapped[int | None] = mapped_column(Integer)           # so'ragan xodim
    voided_at: Mapped[datetime | None] = mapped_column(DateTime)       # asl yozuv bekor qilingan vaqt
    job_id: Mapped[int | None] = mapped_column(Integer)                # kitobcha: qaysi chop etish buyurtmasi
    student_id: Mapped[int | None] = mapped_column(Integer)            # kitobcha: qaysi o'quvchi to'ladi
    owner_id: Mapped[int | None] = mapped_column(Integer)              # kitobcha muallifi (o'qituvchi ulushi)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Murojaat(Base):
    """Ota-ona / o'quvchi murojaati: savol, taklif, shikoyat, to'lov masalasi. Rahbar (va kerakli xodim) javob beradi."""
    __tablename__ = "murojaatlar"
    id: Mapped[int] = mapped_column(primary_key=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("parents.id"))
    student_id: Mapped[int | None] = mapped_column(ForeignKey("students.id"))
    from_tg: Mapped[int | None] = mapped_column(BigInteger)
    category: Mapped[str] = mapped_column(String(20))           # ustoz | savol | taklif | shikoyat | tolov | boshqa
    to_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))   # «ustoz»: qaysi o'qituvchiga
    text: Mapped[str | None] = mapped_column(Text)
    file_id: Mapped[str | None] = mapped_column(String(200))
    file_kind: Mapped[str | None] = mapped_column(String(20))   # photo | voice | document
    status: Mapped[str] = mapped_column(String(20), default="yangi")   # yangi | javob | yopildi
    answer: Mapped[str | None] = mapped_column(Text)
    answered_by: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime)
    rating: Mapped[int | None] = mapped_column(Integer)          # ota-ona javobdan qoniqdimi: 1 | 0
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class StockItem(Base):
    """Hisobdagi tovar: qog'oz, kitob, kartrij va h.k. Xodimlarga «hisobdor» qilib beriladi."""
    __tablename__ = "stock_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    unit: Mapped[str] = mapped_column(String(20), default="dona")          # varaq | dona | pachka ...
    service_id: Mapped[int | None] = mapped_column(ForeignKey("services.id"))   # sotuvdagi xizmat (kitob)
    paper: Mapped[bool] = mapped_column(Boolean, default=False)            # chop etishda sarflanadi (1 sahifa = 1 varaq)
    min_left: Mapped[int] = mapped_column(Integer, default=0)              # shundan kam qolsa — ogohlantirish
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class StockMove(Base):
    """Tovar harakati. holder_id = None — markaz ombori (rahbar), aks holda xodim hisobi.
    kind: kirim | berildi | qaytdi | sotuv | ichki | isrof | sanoq | tuzatish"""
    __tablename__ = "stock_moves"
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("stock_items.id"))
    holder_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    qty: Mapped[int] = mapped_column(Integer)                               # + kirdi, − chiqdi
    kind: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(200))
    sale_id: Mapped[int | None] = mapped_column(Integer)
    pair_id: Mapped[int | None] = mapped_column(Integer)                    # berish/qaytarishning ikkinchi yozuvi
    confirmed: Mapped[bool] = mapped_column(Boolean, default=True)          # xodim qabul qilganmi
    by_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class PrinterCount(Base):
    __tablename__ = "printer_counts"
    id: Mapped[int] = mapped_column(primary_key=True)
    counter: Mapped[int] = mapped_column(Integer)
    by_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Payout(Base):
    """Xodimga berilgan pul: avans yoki oylik (bonus ichida)."""
    __tablename__ = "payouts"
    id: Mapped[int] = mapped_column(primary_key=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    month: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(20))                     # avans | oylik
    amount: Mapped[int] = mapped_column(Integer)
    method: Mapped[str] = mapped_column(String(20), default="naqd")
    status: Mapped[str] = mapped_column(String(20), default="kutilmoqda")  # kutilmoqda | tasdiq | berildi | olindi | rad
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    given_at: Mapped[datetime | None] = mapped_column(DateTime)
    received_at: Mapped[datetime | None] = mapped_column(DateTime)


class Payroll(Base):
    """Oy yopilgandagi oylik hisob (har xodimga bitta)."""
    __tablename__ = "payrolls"
    __table_args__ = (UniqueConstraint("staff_id", "month"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    month: Mapped[str] = mapped_column(String(20))
    lines: Mapped[list] = mapped_column(JSON, default=list)          # [[nomi, summa], ...]
    gross: Mapped[int] = mapped_column(Integer, default=0)
    avans: Mapped[int] = mapped_column(Integer, default=0)
    bonus: Mapped[int] = mapped_column(Integer, default=0)
    penalty: Mapped[int] = mapped_column(Integer, default=0)
    net: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class BonusLedger(Base):
    """Har oy har rol bo'yicha ball natijasi so'mda — 6 oy yig'iladi (dekabr/iyun) yoki har oy beriladi."""
    __tablename__ = "bonus_ledger"
    id: Mapped[int] = mapped_column(primary_key=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    month: Mapped[str] = mapped_column(String(20))
    role: Mapped[str] = mapped_column(String(20))
    points: Mapped[int] = mapped_column(Integer)
    value: Mapped[int] = mapped_column(Integer)                      # 1 ball narxi
    amount: Mapped[int] = mapped_column(Integer)                     # + bonus / − jarima
    status: Mapped[str] = mapped_column(String(20), default="yigilmoqda")  # yigilmoqda | tolandi | ushlandi
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Achievement(Base):
    """O'quvchi yutug'i (sertifikat, OTM, maktab, olimpiada) — hujjat bilan, rahbar tasdig'idan keyin."""
    __tablename__ = "achievements"
    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("groups.id"))
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    kind: Mapped[str] = mapped_column(String(20))
    level: Mapped[str | None] = mapped_column(String(20))
    detail: Mapped[str | None] = mapped_column(String(200))
    region: Mapped[str | None] = mapped_column(String(80))
    file_id: Mapped[str | None] = mapped_column(String(200))
    points: Mapped[int] = mapped_column(Integer, default=0)
    year: Mapped[str] = mapped_column(String(20))                 # o'quv yili: "2026-2027"
    status: Mapped[str] = mapped_column(String(20), default="kutilmoqda")   # kutilmoqda | tasdiq | rad
    by_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class PrintBook(Base):
    """Kitobcha (kutubxona): fan bo'yicha saqlanadi. saved=False — bir martalik (kutubxonada ko'rinmaydi)."""
    __tablename__ = "print_books"
    id: Mapped[int] = mapped_column(primary_key=True)
    subject: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(150))
    pages: Mapped[int] = mapped_column(Integer)                    # bet soni
    layout: Mapped[str] = mapped_column(String(10), default="buklet")   # buklet | ikki | bir
    file_id: Mapped[str] = mapped_column(String(250))
    file_kind: Mapped[str] = mapped_column(String(20), default="document")
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))   # yuklagan o'qituvchi — ulush unga
    saved: Mapped[bool] = mapped_column(Boolean, default=True)
    price: Mapped[int | None] = mapped_column(Integer)             # qat'iy narx (dona); None — varaq × narx
    bought: Mapped[bool] = mapped_column(Boolean, default=False)   # markaz sotib olgan — muallif ulushi yo'q
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class PrintJob(Base):
    """Chop etish so'rovi: ichki (bepul hujjat) yoki kitob (pullik kitobcha). Admin chiqarib beradi."""
    __tablename__ = "print_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))                  # ichki | kitob
    staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))   # so'ragan xodim
    book_id: Mapped[int | None] = mapped_column(ForeignKey("print_books.id"))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("groups.id"))
    copies: Mapped[int] = mapped_column(Integer, default=1)
    pages: Mapped[int] = mapped_column(Integer)                    # 1 nusxadagi bet
    layout: Mapped[str] = mapped_column(String(10), default="bir")  # bir | ikki | buklet
    auto_price: Mapped[int | None] = mapped_column(Integer)        # varaq hisobidagi narx (qo'lda o'zgartirilsa)
    bought: Mapped[bool] = mapped_column(Boolean, default=False)   # sotib olingan material
    sheets: Mapped[int] = mapped_column(Integer)                   # 1 nusxadagi varaq
    price: Mapped[int] = mapped_column(Integer, default=0)         # kitob: 1 nusxa narxi
    file_id: Mapped[str | None] = mapped_column(String(250))
    file_kind: Mapped[str | None] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(15), default="yangi")   # yangi | chiqarildi | bekor
    done_by: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    done_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class PrintTask(Base):
    """Printer dasturiga (admin kompyuteri) yuboriladigan topshiriq: butun fayl yoki ikki tomonlamaning old/orqa qismi."""
    __tablename__ = "print_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("print_jobs.id"))   # None — sinov varag'i
    side: Mapped[str] = mapped_column(String(10), default="all")    # all | front | back
    printer: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(10), default="navbat")   # navbat | yuborildi | tayyor | xato | bekor
    error: Mapped[str | None] = mapped_column(String(300))
    pages: Mapped[int | None] = mapped_column(Integer)              # chiqariladigan sahifalar
    by_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    done_at: Mapped[datetime | None] = mapped_column(DateTime)


class PrintLog(Base):
    """Windows chop etish jurnali (kompyuterdan nima chiqqan bo'lsa — bot orqali yoki botsiz)."""
    __tablename__ = "print_logs"
    __table_args__ = (UniqueConstraint("rid"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    rid: Mapped[int] = mapped_column(BigInteger)                     # Windows hodisa raqami
    at: Mapped[datetime] = mapped_column(DateTime)                   # UTC
    printer: Mapped[str] = mapped_column(String(120))
    doc: Mapped[str] = mapped_column(String(250))
    user: Mapped[str | None] = mapped_column(String(80))
    pages: Mapped[int] = mapped_column(Integer, default=0)
    task_id: Mapped[int | None] = mapped_column(Integer)             # bot topshirig'i bo'lsa
    status: Mapped[str] = mapped_column(String(10), default="yangi")    # bot | yangi | ichki | sotuv | isrof
    by_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))   # kim belgiladi
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Moc(Base):
    """MOC imtihon yoki tayyor PDF nazorat testi: o'qituvchining PDF savollari + bot javob varaqlari."""
    __tablename__ = "mocs"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10), default="moc")          # moc | nazorat
    title: Mapped[str] = mapped_column(String(150))
    spec: Mapped[str] = mapped_column(Text)                                # format matni (app/logic/moc.py)
    date: Mapped[date] = mapped_column(Date)
    group_ids: Mapped[list] = mapped_column(JSON, default=list)
    exam_id: Mapped[int | None] = mapped_column(Integer)                   # nazorat: haftalik nazorat
    n_variants: Mapped[int] = mapped_column(Integer, default=1)
    booklets: Mapped[dict] = mapped_column(JSON, default=dict)             # {"A": {"file_id":…, "pages":…}}
    keys: Mapped[dict] = mapped_column(JSON, default=dict)                 # {"A": "ABCD.."}
    price: Mapped[int] = mapped_column(Integer, default=0)                 # tashqi qatnashchi uchun
    status: Mapped[str] = mapped_column(String(15), default="tayyor")      # tayyor | yakun | bekor
    created_by: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class MocSeat(Base):
    """Bitta qatnashchi (guruh o'quvchisi, tashqi yoki bo'sh varaq) va uning javoblari/natijasi."""
    __tablename__ = "moc_seats"
    id: Mapped[int] = mapped_column(primary_key=True)
    moc_id: Mapped[int] = mapped_column(ForeignKey("mocs.id"))
    enrollment_id: Mapped[int | None] = mapped_column(Integer)
    student_id: Mapped[int | None] = mapped_column(Integer)
    name: Mapped[str | None] = mapped_column(String(120))                  # None — bo'sh varaq, hali nomsiz
    phone: Mapped[str | None] = mapped_column(String(20))
    tg_id: Mapped[int | None] = mapped_column(BigInteger)                  # chipta QR orqali ulangan
    blank: Mapped[bool] = mapped_column(Boolean, default=False)
    variant: Mapped[str | None] = mapped_column(String(2))
    code: Mapped[str] = mapped_column(String(20))
    token: Mapped[str] = mapped_column(String(16))
    answers: Mapped[str | None] = mapped_column(String(120))
    unsure: Mapped[list | None] = mapped_column(JSON)
    scanned: Mapped[bool] = mapped_column(Boolean, default=False)
    absent: Mapped[bool] = mapped_column(Boolean, default=False)
    baho: Mapped[dict] = mapped_column(JSON, default=dict)                 # {"Writing": 55}
    online: Mapped[dict | None] = mapped_column(JSON)                      # online MOC: boshlash/topshirish, chek, rasmlar
    result: Mapped[dict | None] = mapped_column(JSON)
    paid: Mapped[int] = mapped_column(Integer, default=0)
    pay_method: Mapped[str | None] = mapped_column(String(10))
    entered_by: Mapped[int | None] = mapped_column(Integer)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Certificate(Base):
    """Berilgan sertifikat: QR orqali haqiqiyligi tekshiriladi, PDF qayta yuborilishi mumkin."""
    __tablename__ = "certificates"
    __table_args__ = (UniqueConstraint("kind", "ref", "who"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))       # group_place | month_place | moc_level | moc_place | perfect | star | growth
    ref: Mapped[str] = mapped_column(String(40))        # exam:12 | month:2026-11 | moc:3 | star:2026-11:g5
    who: Mapped[str] = mapped_column(String(20))        # s<o'quvchi id> | z<MOC o'rni id>
    student_id: Mapped[int | None] = mapped_column(Integer)
    seat_id: Mapped[int | None] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(120))
    place: Mapped[int | None] = mapped_column(Integer)
    level: Mapped[str | None] = mapped_column(String(20))
    data: Mapped[dict] = mapped_column(JSON, default=dict)     # chizish uchun matnlar
    token: Mapped[str] = mapped_column(String(12))
    file_id: Mapped[str | None] = mapped_column(String(250))
    sent: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class PrinterUse(Base):
    """Bepul (ichki) chop etish: test varaqlari, markaz hujjatlari, o'qituvchi hujjatlari, texnik xato/isrof."""
    __tablename__ = "printer_uses"
    id: Mapped[int] = mapped_column(primary_key=True)
    category: Mapped[str] = mapped_column(String(20))            # test | markaz | oqituvchi | isrof
    pages: Mapped[int] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(200))
    staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))   # kimning hujjati (o'qituvchi)
    test_id: Mapped[int | None] = mapped_column(Integer)
    by_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class SurveyAnswer(Base):
    """Ota-onalar so'rovnomasi: o'qituvchi ishiga 1–10 baho (o'qituvchiga anonim)."""
    __tablename__ = "survey_answers"
    __table_args__ = (UniqueConstraint("month", "student_id", "group_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    month: Mapped[str] = mapped_column(String(20))
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"))
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    score: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class GroupTeacher(Base):
    """Guruh o'qituvchisi tarixi: o'qituvchi almashsa, to'lov ulushi shu sanadan yangi o'qituvchiga."""
    __tablename__ = "group_teachers"
    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    since: Mapped[datetime] = mapped_column(DateTime)


# ======================= O'quv yo'li va ochiq sayt =======================
class LearnTopic(Base):
    """O'quv yo'lidagi mavzu. code o'zgarmaydi (natijalar shunga bog'langan), tartib — pos, sec_n orqali almashtiriladi."""
    __tablename__ = "learn_topics"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)      # m2-06
    track: Mapped[str] = mapped_column(String(20), index=True)      # m1 | m2 | gm | fz | bi
    sec_n: Mapped[int] = mapped_column(Integer)
    sec: Mapped[str] = mapped_column(String(80))
    pos: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(120))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    content: Mapped[dict] = mapped_column(JSON, default=dict)       # {goals, lesson, examples, video, quiz, pdf}


class LearnQuestion(Base):
    """Savollar banki. Javob kaliti sahifaga oldindan yuborilmaydi."""
    __tablename__ = "learn_questions"
    id: Mapped[int] = mapped_column(primary_key=True)
    topic: Mapped[str] = mapped_column(String(20), index=True)      # mavzu kodi yoki LearnTest.code
    level: Mapped[str] = mapped_column(String(20), default="oson")  # oson | orta | qiyin
    sub: Mapped[str | None] = mapped_column(String(120))            # kichik mavzu (zaif joy tahlili)
    link: Mapped[str | None] = mapped_column(String(20))            # nazorat va imtihon savoli qaysi mavzuga tegishli
    part: Mapped[str | None] = mapped_column(String(20))            # vazifa | chiqish | bo'sh (sayt o'zi bo'ladi)
    text: Mapped[str] = mapped_column(Text)
    options: Mapped[list] = mapped_column(JSON)
    answer: Mapped[int] = mapped_column(Integer)
    solution: Mapped[str | None] = mapped_column(Text)
    figure: Mapped[str | None] = mapped_column(Text)
    sample: Mapped[bool] = mapped_column(Boolean, default=False)    # kirmasdan ko'rinadigan namuna savol
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class LearnTest(Base):
    """Fayl bilan yuklangan tayyor test: bo'lim nazorati yoki sinov imtihoni. Savollari learn_questions da, topic = code."""
    __tablename__ = "learn_tests"
    code: Mapped[str] = mapped_column(String(20), primary_key=True)  # nz:m2:5 (bo'lim raqami) | im:m2:1
    title: Mapped[str] = mapped_column(String(120), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    minutes: Mapped[int | None] = mapped_column(Integer)
    count: Mapped[int | None] = mapped_column(Integer)              # bitta urinishda nechta savol (bo'sh = hammasi)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class LearnNote(Base):
    """O'quvchi mavzu ichidan yozgan kamchilik yoki taklif. Rahbarga botda boradi."""
    __tablename__ = "learn_notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    tg_id: Mapped[int] = mapped_column(BigInteger, index=True)
    name: Mapped[str] = mapped_column(String(80), default="")
    topic: Mapped[str] = mapped_column(String(20), index=True)
    place: Mapped[str] = mapped_column(String(200), default="")      # qaysi ekran yoki savol
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LearnProgress(Base):
    """Bitta odamning bitta mavzudagi holati (faqat o'ziga ko'rinadi)."""
    __tablename__ = "learn_progress"
    __table_args__ = (UniqueConstraint("tg_id", "topic"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tg_id: Mapped[int] = mapped_column(BigInteger, index=True)
    topic: Mapped[str] = mapped_column(String(20))
    lesson: Mapped[float] = mapped_column(Float, default=0)
    examples: Mapped[float] = mapped_column(Float, default=0)
    practice: Mapped[float] = mapped_column(Float, default=0)
    best: Mapped[int] = mapped_column(Integer, default=0)           # mavzu testining eng yaxshi natijasi, %
    opened: Mapped[bool] = mapped_column(Boolean, default=False)    # «baribir ochish»
    passed_at: Mapped[datetime | None] = mapped_column(DateTime)
    rev_stage: Mapped[int | None] = mapped_column(Integer)          # takrorlash: nechta bosqich o'tildi (L.REVIEW)
    rev_due: Mapped[date | None] = mapped_column(Date)              # keyingi takrorlash kuni; bo'sh va bosqich to'liq = tugadi


class LearnRun(Base):
    """Bitta mashq yoki test. tg_id bo'sh — kirmagan odam (namuna savollar)."""
    __tablename__ = "learn_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    token: Mapped[str] = mapped_column(String(40), unique=True)
    tg_id: Mapped[int | None] = mapped_column(BigInteger, index=True)
    kind: Mapped[str] = mapped_column(String(20))                   # mashq (vazifa) | test (chiqish testi) | nazorat | daraja | variant | imtihon | takror | namuna
    ref: Mapped[str] = mapped_column(String(20), default="")        # mavzu kodi | m2:2 (bo'lim yoki imtihon raqami) | m2
    qids: Mapped[list] = mapped_column(JSON)
    perms: Mapped[list] = mapped_column(JSON)
    ans: Mapped[list] = mapped_column(JSON)
    flags: Mapped[list] = mapped_column(JSON, default=list)
    correct: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class WebSession(Base):
    """Saytga kirgan brauzer. Kalitning o'zi emas, xeshi saqlanadi."""
    __tablename__ = "web_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)
    tg_id: Mapped[int] = mapped_column(BigInteger, index=True)
    name: Mapped[str] = mapped_column(String(80), default="")
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class WebLogin(Base):
    """Saytga kirish so'rovi: saytdagi raqam botda tanlansa tasdiqlanadi. 5 daqiqa yashaydi."""
    __tablename__ = "web_logins"
    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    secret: Mapped[str] = mapped_column(String(64))                 # brauzer kalitining xeshi
    num: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="yangi")  # yangi | ok | rad
    tg_id: Mapped[int | None] = mapped_column(BigInteger)
    name: Mapped[str] = mapped_column(String(80), default="")
    rozi: Mapped[str | None] = mapped_column(String(10))           # shartlarga rozilik: katta | vasiy
    expires_at: Mapped[datetime] = mapped_column(DateTime)
