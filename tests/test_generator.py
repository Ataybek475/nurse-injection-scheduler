"""Тесты генератора уколов."""

from __future__ import annotations

from datetime import date, timedelta

from scheduler.generator import generate_all, generate_injections
from scheduler.models import Prescription


def _prescription(start: date, end: date, interval: int, tolerance: int = 0) -> Prescription:
    return Prescription("P001", "Иванов И.И.", start, end, interval, tolerance)


def test_interval_one_day_generates_every_day() -> None:
    start = date(2026, 3, 2)
    injections = generate_injections(_prescription(start, start + timedelta(days=4), 1))
    assert [item.ideal_date for item in injections] == [
        start + timedelta(days=offset) for offset in range(5)
    ]
    assert all(item.scheduled_date is None for item in injections)


def test_interval_two_days_generates_correct_dates() -> None:
    injections = generate_injections(
        _prescription(date(2026, 3, 1), date(2026, 3, 7), 2)
    )
    assert [item.ideal_date for item in injections] == [
        date(2026, 3, 1),
        date(2026, 3, 3),
        date(2026, 3, 5),
        date(2026, 3, 7),
    ]


def test_end_not_on_interval_grid_is_not_exceeded() -> None:
    injections = generate_injections(
        _prescription(date(2026, 3, 1), date(2026, 3, 6), 2)
    )
    assert [item.ideal_date for item in injections] == [
        date(2026, 3, 1),
        date(2026, 3, 3),
        date(2026, 3, 5),
    ]


def test_start_equals_end_gives_one_injection() -> None:
    day = date(2026, 3, 10)
    injections = generate_injections(_prescription(day, day, 3))
    assert len(injections) == 1
    assert injections[0].ideal_date == day


def test_interval_longer_than_course_gives_one_injection() -> None:
    start = date(2026, 3, 1)
    injections = generate_injections(_prescription(start, start + timedelta(days=3), 10))
    assert [item.ideal_date for item in injections] == [start]


def test_tolerance_is_copied_to_every_injection() -> None:
    injections = generate_injections(
        _prescription(date(2026, 3, 2), date(2026, 3, 6), 2, tolerance=2)
    )
    assert len(injections) == 3
    assert {item.tolerance for item in injections} == {2}
    assert {item.patient_id for item in injections} == {"P001"}
    assert {item.patient_name for item in injections} == {"Иванов И.И."}


def test_generate_all_combines_prescriptions_in_order() -> None:
    prescriptions = [
        Prescription("P001", "Иванов И.И.", date(2026, 3, 1), date(2026, 3, 5), 2, 1),
        Prescription("P002", "Петрова А.С.", date(2026, 3, 2), date(2026, 3, 4), 1, 0),
    ]
    injections = generate_all(prescriptions)
    assert [item.patient_id for item in injections] == [
        "P001", "P001", "P001", "P002", "P002", "P002"
    ]
    assert len(generate_all([])) == 0
