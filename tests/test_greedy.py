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


def test_zero_tolerance_keeps_ideal_dates_and_marks_conflicts() -> None:
    ideal = date(2026, 3, 10)
    injections = _same_day(3, ideal, tolerance=0)
    schedule = greedy_schedule(injections, max_per_day=2)
    assert [item.scheduled_date for item in schedule.injections] == [ideal] * 3
    assert schedule.max_load == 3
    assert is_feasible(schedule.load, 2) is False
    assert [item.conflict for item in schedule.injections] == [False, False, True]
    assert [item.conflict for item in injections] == [False, False, False]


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


def test_all_days_over_limit_marks_conflicts_but_balances() -> None:
    ideal = date(2026, 3, 10)
    schedule = greedy_schedule(_same_day(10, ideal, tolerance=1), max_per_day=2)
    assert schedule.max_load == 4
    assert is_feasible(schedule.load, 2) is False
    assert sum(item.conflict for item in schedule.injections) == 4
    assert sum(schedule.load.values()) == 10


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


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_invalid_max_per_day(limit: object) -> None:
    with pytest.raises(ValueError):
        greedy_schedule([], max_per_day=limit)  # type: ignore[arg-type]
