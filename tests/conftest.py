from datetime import date

import pytest


@pytest.fixture(autouse=True)
def _fixed_today(monkeypatch):
    """Qarz hisobi sanaga bog'liq (5-dekabrdan) — testlar real soatga qaramasin. Aniq sana kerak bo'lgan test o'zi patch qiladi."""
    from app import services as S
    monkeypatch.setattr(S, "today", lambda: date(2026, 12, 10))
