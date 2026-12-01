from datetime import date
from io import BytesIO

from openpyxl import load_workbook
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot import roster_export as RE
from app.db.models import Base, Enrollment, Group, Parent, Student, StudentParent


async def test_roster_rows_and_xlsx():
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sess = async_sessionmaker(eng, expire_on_commit=False)
    async with sess() as s:
        g = Group(name="Matematika toq", days="toq")
        a, b, gone = Student(full_name="Ali Valiyev", phone="+998901111111"), Student(full_name="Bobur Karimov"), Student(full_name="Ketgan", status="ketgan")
        p1, p2 = Parent(full_name="Ota", phone="+998902222222", tg_id=5), Parent(full_name="Ona", phone="+998903333333")
        s.add_all([g, a, b, gone, p1, p2]); await s.flush()
        s.add_all([Enrollment(student_id=a.id, group_id=g.id, join_date=date(2026, 11, 1), registered_at=date(2026, 11, 1)),
                   StudentParent(student_id=a.id, parent_id=p1.id), StudentParent(student_id=a.id, parent_id=p2.id)])
        await s.commit()
        rows = await RE.roster_rows(s)
    assert [r[1] for r in rows] == ["Ali Valiyev", "Bobur Karimov"]            # ketgan chiqmaydi; guruhlisi birinchi
    assert rows[0][2] == "Matematika toq" and rows[0][3] == "+998901111111" and rows[0][5] == "+998902222222"
    assert rows[0][7] == "+998903333333" and rows[0][8] == "ha" and rows[1][8] == "yo'q"
    ws = load_workbook(BytesIO(RE.build_xlsx(rows))).active
    assert ws.max_row == 3 and ws["B1"].value == "Ism familiya"
    await eng.dispose()
