"""Тесты генератора уколов."""

from __future__ import annotations

from datetime import date, timedelta

from scheduler.generator import generate_all, generate_injections
from scheduler.models import Prescription


def _prescription(
    start: date, count: int, interval: int, tolerance: int = 0
) -> Prescription:
    return Prescription("P001", "Иванов И.И.", start, interval, count, tolerance)


def test_interval_one_day_generates_exact_count_every_day() -> None:
    start = date(2026, 3, 2)
    injections = generate_injections(_prescription(start, 5, 1))
    assert [item.ideal_date for item in injections] == [
        start + timedelta(days=offset) for offset in range(5)
    ]
    assert all(item.scheduled_date is None for item in injections)


def test_interval_two_days_generates_correct_dates() -> None:
    presc = _prescription(date(2026, 3, 1), 4, 2)
    injections = generate_injections(presc)
    assert [item.ideal_date for item in injections] == [
        date(2026, 3, 1),
        date(2026, 3, 3),
        date(2026, 3, 5),
        date(2026, 3, 7),
    ]
    assert presc.calculated_end_date == date(2026, 3, 7)


def test_count_five_interval_two_end_is_start_plus_eight_days() -> None:
    presc = _prescription(date(2026, 3, 3), 5, 2, tolerance=1)
    injections = generate_injections(presc)
    assert len(injections) == 5
    assert [item.ideal_date for item in injections] == [
        date(2026, 3, 3),
        date(2026, 3, 5),
        date(2026, 3, 7),
        date(2026, 3, 9),
        date(2026, 3, 11),
    ]
    assert presc.calculated_end_date == date(2026, 3, 3) + timedelta(days=8)
    assert {item.tolerance for item in injections} == {1}


def test_single_injection_gives_calculated_end_equal_start() -> None:
    day = date(2026, 3, 10)
    presc = _prescription(day, 1, 3)
    injections = generate_injections(presc)
    assert len(injections) == 1
    assert injections[0].ideal_date == day
    assert presc.calculated_end_date == day


def test_tolerance_is_copied_for_interval_more_than_one() -> None:
    injections = generate_injections(
        _prescription(date(2026, 3, 2), 3, 2, tolerance=2)
    )
    assert len(injections) == 3
    assert {item.tolerance for item in injections} == {2}
    assert {item.patient_id for item in injections} == {"P001"}
    assert {item.patient_name for item in injections} == {"Иванов И.И."}


def test_interval_one_forces_zero_tolerance() -> None:
    injections = generate_injections(
        _prescription(date(2026, 3, 2), 5, 1, tolerance=2)
    )
    assert len(injections) == 5
    assert {item.tolerance for item in injections} == {0}


def test_generate_all_combines_prescriptions_in_order() -> None:
    prescriptions = [
        Prescription("P001", "Иванов И.И.", date(2026, 3, 1), 2, 3, 1),
        Prescription("P002", "Петрова А.С.", date(2026, 3, 2), 1, 3, 0),
    ]
    injections = generate_all(prescriptions)
    assert [item.patient_id for item in injections] == [
        "P001", "P001", "P001", "P002", "P002", "P002"
    ]
    assert len(generate_all([])) == 0
