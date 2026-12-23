"""Тесты текстового, HTML- и ICS-календаря."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from scheduler.calendar_view import (
    _fold_ics_line,
    to_html_calendar,
    to_ics,
    to_text_calendar,
)
from scheduler.metrics import build_schedule
from scheduler.models import Injection


def _schedule_with_overload() -> object:
    monday = date(2026, 3, 2)
    injections = [
        Injection("P1", "Иванов И.И.", monday, scheduled_date=monday),
        Injection("P2", "Петрова А.С.", monday, scheduled_date=monday),
        Injection("P3", "Опасный <script>", monday, scheduled_date=monday),
        Injection("P4", "Смирнов Д.В.", monday + timedelta(days=1), scheduled_date=monday + timedelta(days=7)),
    ]
    return build_schedule(injections)


def test_text_calendar_contains_table_and_patients() -> None:
    schedule = _schedule_with_overload()
    monday = date(2026, 3, 2)
    text = to_text_calendar(schedule, monday)  # type: ignore[arg-type]
    assert "Расписание уколов" in text
    assert "| День недели | Дата | Нагрузка | Пациенты |" in text
    assert "| Понедельник | 2026-03-02 | 3 |" in text
    assert "Иванов И.И. (P1)" in text
    assert "| Понедельник | 2026-03-09 | 1 | Смирнов Д.В. (P4) |" in text
    assert "| Вторник | 2026-03-03 | 0 | — |" in text
    assert "Всего уколов: 4" in text
    assert "Макс. нагрузка: 3" in text


def test_text_calendar_empty_schedule() -> None:
    schedule = build_schedule([])
    text = to_text_calendar(schedule, date(2026, 3, 2))
    assert "| Понедельник | 2026-03-02 | 0 | — |" in text
    assert "| Воскресенье | 2026-03-08 | 0 | — |" in text
    assert "Всего уколов: 0" in text


def test_html_calendar_writes_file_with_highlighting(tmp_path) -> None:
    schedule = _schedule_with_overload()
    target = tmp_path / "nested" / "calendar.html"
    path = to_html_calendar(schedule, date(2026, 3, 2), str(target), max_per_day=2)  # type: ignore[arg-type]
    assert path == target
    content = path.read_text(encoding="utf-8")
    assert content.startswith("<!DOCTYPE html>")
    assert "Расписание уколов" in content
    assert "<table>" in content
    assert '<tr class="overloaded">' in content
    assert "Опасный &lt;script&gt;" in content
    assert "<script>" not in content
    assert "Разброс (std)" in content
    assert "Ориентир нагрузки" in content
    assert "Ориентир высокой нагрузки: 2" in content
    assert "Выше ориентира" in content
    assert "Перегруженные дни" not in content
    assert "Конфликты" not in content


def test_html_calendar_full_and_empty_classes(tmp_path) -> None:
    day = date(2026, 3, 2)
    injections = [
        Injection("P1", "Первый", day, scheduled_date=day),
        Injection("P2", "Второй", day, scheduled_date=day),
    ]
    schedule = build_schedule(injections)
    path = to_html_calendar(schedule, day, str(tmp_path / "calendar.html"), max_per_day=2)
    content = path.read_text(encoding="utf-8")
    assert '<tr class="full">' in content
    assert '<tr class="empty">' in content
    assert '<tr class="overloaded">' not in content


def test_html_calendar_empty_and_invalid_limit(tmp_path) -> None:
    schedule = build_schedule([])
    path = to_html_calendar(schedule, date(2026, 3, 2), str(tmp_path / "empty.html"))
    assert path.exists()
    with pytest.raises(ValueError):
        to_html_calendar(schedule, date(2026, 3, 2), str(tmp_path / "bad.html"), max_per_day=0)


def test_ics_export_is_valid_and_escaped(tmp_path) -> None:
    schedule = _schedule_with_overload()
    path = to_ics(schedule, str(tmp_path / "nested" / "schedule.ics"))
    raw = path.read_bytes()
    assert raw.startswith(b"BEGIN:VCALENDAR\r\n")
    assert raw.endswith(b"END:VCALENDAR\r\n")
    content = raw.decode("utf-8")
    assert content.count("BEGIN:VEVENT") == 4
    assert content.count("END:VEVENT") == 4
    assert "DTSTART;VALUE=DATE:20260302" in content
    assert "DTEND;VALUE=DATE:20260303" in content
    assert "DTSTART;VALUE=DATE:20260309" in content
    assert "SUMMARY:Укол: Опасный <script> (P3)" in content
    assert "UID:injection-20260302-0000@nurse-injection-scheduler" in content
    assert "DESCRIPTION:" in content


def test_ics_escapes_text_and_folds_long_lines() -> None:
    injection = Injection(
        "P;1",
        "Иванов, И.И.; тест",
        date(2026, 3, 2),
        scheduled_date=date(2026, 3, 3),
        tolerance=1,
        conflict=True,
    )
    schedule = build_schedule([injection])
    line = _fold_ics_line("DESCRIPTION:" + "я" * 120)
    parts = line.split("\r\n")
    assert len(parts) > 1
    assert all(part.startswith(" ") for part in parts[1:])
    assert all(len(part.encode("utf-8")) <= 75 for part in parts)
    assert line.replace("\r\n ", "") == "DESCRIPTION:" + "я" * 120

    from scheduler.calendar_view import _escape_ics_text

    assert _escape_ics_text("a,b;c\\d\ne") == "a\\,b\\;c\\\\d\\ne"


def test_ics_empty_schedule(tmp_path) -> None:
    schedule = build_schedule([])
    path = to_ics(schedule, str(tmp_path / "empty.ics"))
    content = path.read_text(encoding="utf-8")
    assert content.startswith("BEGIN:VCALENDAR")
    assert "BEGIN:VEVENT" not in content
    assert content.rstrip().endswith("END:VCALENDAR")
