"""Тесты точного поиска с возвратом."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from scheduler.exact import exact_schedule
from scheduler.greedy import greedy_schedule
from scheduler.metrics import compute_metrics
from scheduler.models import Injection


def _by_ideal_counts(
    counts: tuple[int, ...], tolerance: int = 1, base: date = date(2026, 3, 2)
) -> list[Injection]:
    injections: list[Injection] = []
    for offset, count in enumerate(counts):
        for index in range(count):
            injections.append(
                Injection(
                    patient_id=f"P{offset}-{index:02d}",
                    patient_name=f"Пациент {offset}-{index}",
                    ideal_date=base + timedelta(days=offset),
                    tolerance=tolerance,
                )
            )
    return injections


def test_exact_not_worse_than_greedy_on_small_input() -> None:
    ideal = date(2026, 3, 10)
    injections = [
        Injection(f"P{index}", f"Пациент {index}", ideal + timedelta(days=index % 3), tolerance=1)
        for index in range(12)
    ]
    greedy = greedy_schedule(injections, max_per_day=5)
    exact = exact_schedule(injections, max_per_day=5, time_limit_sec=5)
    assert exact is not None
    assert exact.max_load <= greedy.max_load
    assert sum(exact.load.values()) == len(injections)
    assert all(item.conflict is False for item in exact.injections)


def test_exact_fixes_greedy_overload_without_hard_limit() -> None:
    # 12 уколов с идеальной датой 5 марта и 20 — с 6 марта, tolerance=1.
    # Жадный алгоритм даёт max_load=10, точный находит более ровное 8.
    injections = _by_ideal_counts((0, 0, 0, 12, 20), tolerance=1)
    greedy = greedy_schedule(injections, max_per_day=8)
    assert greedy.max_load == 10

    exact = exact_schedule(injections, max_per_day=8, time_limit_sec=5)
    assert exact is not None
    assert exact.max_load <= 8
    assert exact.max_load == 8
    assert sum(exact.load.values()) == 32

    for item in exact.injections:
        assert item.scheduled_date is not None
        assert abs((item.scheduled_date - item.ideal_date).days) <= item.tolerance
        assert item.conflict is False


def test_exact_ignores_max_per_day_as_hard_capacity() -> None:
    ideal = date(2026, 3, 10)
    injections = [
        Injection(f"P{index}", f"Пациент {index}", ideal, tolerance=0)
        for index in range(10)
    ]
    assert greedy_schedule(injections, max_per_day=8).max_load == 10
    exact = exact_schedule(injections, max_per_day=8, time_limit_sec=2)
    assert exact is not None
    assert exact.max_load == 10
    assert len(exact.injections) == 10
    assert [item.scheduled_date for item in exact.injections] == [ideal] * 10


def test_exact_zero_time_limit_returns_greedy_schedule() -> None:
    injections = _by_ideal_counts((0, 0, 0, 12, 20), tolerance=1)
    greedy = greedy_schedule(injections, max_per_day=8)
    exact = exact_schedule(injections, max_per_day=8, time_limit_sec=0)
    assert exact is not None
    assert exact.max_load == greedy.max_load
    assert len(exact.injections) == len(injections)


def test_exact_returns_greedy_when_it_is_already_optimal() -> None:
    ideal = date(2026, 3, 10)
    injections = [
        Injection(f"P{index}", f"Пациент {index}", ideal, tolerance=0)
        for index in range(4)
    ]
    schedule = exact_schedule(injections, max_per_day=8, time_limit_sec=1)
    assert schedule is not None
    assert schedule.max_load == 4
    assert [item.scheduled_date for item in schedule.injections] == [ideal] * 4


def test_exact_zero_tolerance_places_all_on_ideal_dates() -> None:
    injections = [
        Injection("P1", "Первый", date(2026, 3, 10), tolerance=0),
        Injection("P2", "Второй", date(2026, 3, 11), tolerance=0),
    ]
    schedule = exact_schedule(injections, max_per_day=8, time_limit_sec=1)
    assert schedule is not None
    assert compute_metrics(schedule.injections)["max_load"] == 1
    assert [item.scheduled_date for item in schedule.injections] == [
        date(2026, 3, 10),
        date(2026, 3, 11),
    ]


def test_exact_same_patient_never_twice_in_one_day() -> None:
    base = date(2026, 3, 10)
    injections = [
        Injection("P1", "Один П.П.", base + timedelta(days=2 * index), tolerance=2)
        for index in range(4)
    ]
    injections.extend(
        Injection(f"Q{index:02d}", f"Другой {index}", base, tolerance=1)
        for index in range(8)
    )
    schedule = exact_schedule(injections, max_per_day=4, time_limit_sec=5)
    assert schedule is not None
    p1_dates = [
        item.scheduled_date for item in schedule.injections if item.patient_id == "P1"
    ]
    assert len(p1_dates) == 4
    assert len(set(p1_dates)) == 4
    for item in schedule.injections:
        assert item.scheduled_date is not None
        assert abs((item.scheduled_date - item.ideal_date).days) <= item.tolerance


def test_exact_empty_input() -> None:
    schedule = exact_schedule([], max_per_day=8, time_limit_sec=1)
    assert schedule is not None
    assert schedule.injections == []
    assert schedule.max_load == 0
    assert schedule.avg_load == 0.0


@pytest.mark.parametrize("limit", [0, -2, True])
def test_exact_invalid_max_per_day(limit: object) -> None:
    with pytest.raises(ValueError):
        exact_schedule([], max_per_day=limit, time_limit_sec=1)  # type: ignore[arg-type]


def test_exact_invalid_time_limit() -> None:
    with pytest.raises(ValueError):
        exact_schedule([], max_per_day=8, time_limit_sec=-1)
