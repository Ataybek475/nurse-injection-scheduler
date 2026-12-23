"""Тесты жадного алгоритма."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from scheduler.greedy import greedy_schedule
from scheduler.metrics import is_feasible
from scheduler.models import Injection


def _same_day(count: int, ideal: date, tolerance: int) -> list[Injection]:
    return [
        Injection(f"P{index:03d}", f"Пациент {index}", ideal, tolerance=tolerance)
        for index in range(count)
    ]


def test_zero_tolerance_keeps_ideal_dates_without_conflicts() -> None:
    ideal = date(2026, 3, 10)
    injections = _same_day(3, ideal, tolerance=0)
    schedule = greedy_schedule(injections, max_per_day=2)
    assert [item.scheduled_date for item in schedule.injections] == [ideal] * 3
    assert schedule.max_load == 3
    # max_per_day — только ориентир, а не ошибка и не запрет.
    assert is_feasible(schedule.load, 2) is False
    assert all(item.conflict is False for item in schedule.injections)
    assert all(item.conflict is False for item in injections)


def test_no_hard_limit_places_all_injections_even_over_guideline() -> None:
    ideal = date(2026, 3, 10)
    schedule = greedy_schedule(_same_day(30, ideal, tolerance=1), max_per_day=2)
    assert len(schedule.injections) == 30
    assert sum(schedule.load.values()) == 30
    assert schedule.max_load == 10
    assert all(item.conflict is False for item in schedule.injections)
    assert all(item.scheduled_date is not None for item in schedule.injections)


def test_tolerance_one_balances_same_day_injections() -> None:
    ideal = date(2026, 3, 10)
    schedule = greedy_schedule(_same_day(6, ideal, tolerance=1), max_per_day=4)
    assert schedule.max_load == 2
    assert is_feasible(schedule.load, 4) is True
    assert all(item.conflict is False for item in schedule.injections)
    assert all(
        abs((item.scheduled_date - ideal).days) <= 1  # type: ignore[operator]
        for item in schedule.injections
    )
    assert dict(schedule.load) == {
        ideal - timedelta(days=1): 2,
        ideal: 2,
        ideal + timedelta(days=1): 2,
    }


def test_max_load_does_not_exceed_limit_when_capacity_exists() -> None:
    ideal = date(2026, 3, 10)
    injections = _same_day(24, ideal, tolerance=2)
    schedule = greedy_schedule(injections, max_per_day=8)
    assert schedule.max_load <= 8
    assert is_feasible(schedule.load, 8) is True
    assert all(item.conflict is False for item in schedule.injections)
    assert all(
        abs((item.scheduled_date - ideal).days) <= 2  # type: ignore[operator]
        for item in schedule.injections
    )


def test_same_patient_never_gets_two_injections_in_one_day() -> None:
    base = date(2026, 3, 10)
    patient_items = [
        Injection("P1", "Один П.П.", base + timedelta(days=2 * index), tolerance=2)
        for index in range(4)
    ]
    others = [
        Injection(f"Q{index:02d}", f"Другой {index}", base, tolerance=2)
        for index in range(16)
    ]
    schedule = greedy_schedule(patient_items + others, max_per_day=4)
    p1_dates = [
        item.scheduled_date for item in schedule.injections if item.patient_id == "P1"
    ]
    assert len(p1_dates) == 4
    assert len(set(p1_dates)) == 4
    for item in patient_items:
        scheduled = next(
            result.scheduled_date
            for result in schedule.injections
            if result.patient_id == "P1" and result.ideal_date == item.ideal_date
        )
        assert scheduled is not None
        assert abs((scheduled - item.ideal_date).days) <= item.tolerance


def test_fixed_done_injections_stay_fixed_and_block_patient_day() -> None:
    base = date(2026, 3, 10)
    fixed = Injection(
        "P1", "Один П.П.", base, scheduled_date=base, tolerance=0
    )
    pending = [
        Injection("P1", "Один П.П.", base + timedelta(days=2), tolerance=2),
        Injection("P2", "Второй В.В.", base, tolerance=1),
    ]
    schedule = greedy_schedule(pending, max_per_day=2, fixed=[fixed])
    assert len(schedule.injections) == 2
    p1_pending = next(
        item for item in schedule.injections if item.patient_id == "P1"
    )
    assert p1_pending.scheduled_date is not None
    assert p1_pending.scheduled_date != base
    assert abs((p1_pending.scheduled_date - p1_pending.ideal_date).days) <= 2


def test_output_is_sorted_by_ideal_date_and_has_metrics() -> None:
    first = date(2026, 3, 12)
    second = date(2026, 3, 10)
    injections = [
        Injection("P1", "Первый", first),
        Injection("P2", "Второй", second, tolerance=1),
    ]
    schedule = greedy_schedule(injections, max_per_day=8)
    assert [item.ideal_date for item in schedule.injections] == [second, first]
    assert sum(schedule.load.values()) == 2
    assert schedule.max_load == 1
    assert schedule.avg_load == pytest.approx(1.0)
    assert schedule.std_load == pytest.approx(0.0)
    assert [item.scheduled_date for item in injections] == [None, None]


def test_empty_injections() -> None:
    schedule = greedy_schedule([], max_per_day=8)
    assert schedule.injections == []
    assert schedule.load == {}
    assert schedule.max_load == 0
    assert schedule.avg_load == 0.0
    assert schedule.std_load == 0.0


def test_negative_tolerance_is_rejected() -> None:
    bad = Injection("P1", "Первый", date(2026, 3, 10))
    bad.tolerance = -1
    with pytest.raises(ValueError):
        greedy_schedule([bad], max_per_day=8)


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_invalid_max_per_day(limit: object) -> None:
    with pytest.raises(ValueError):
        greedy_schedule([], max_per_day=limit)  # type: ignore[arg-type]
