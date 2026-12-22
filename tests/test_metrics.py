"""Тесты метрик нагрузки."""

from __future__ import annotations

import math
from datetime import date

import pytest

from scheduler.metrics import build_schedule, compute_metrics, effective_date, is_feasible
from scheduler.models import Injection


def test_compute_metrics_counts_known_loads() -> None:
    day1 = date(2026, 3, 2)
    day2 = date(2026, 3, 3)
    day3 = date(2026, 3, 4)
    injections = [
        Injection("P1", "Первый", day1),
        Injection("P2", "Второй", day1),
        Injection("P3", "Третий", day1),
        Injection("P4", "Четвёртый", day2),
        Injection("P5", "Пятый", day3),
        Injection("P6", "Шестой", day3),
    ]
    metrics = compute_metrics(injections)
    assert metrics["load"] == {day1: 3, day2: 1, day3: 2}
    assert metrics["max_load"] == 3
    assert metrics["avg_load"] == pytest.approx(2.0)
    assert metrics["std_load"] == pytest.approx(math.sqrt(2 / 3))
    assert metrics["imbalance"] == pytest.approx(1.0)


def test_compute_metrics_uses_scheduled_date_when_present() -> None:
    ideal = date(2026, 3, 2)
    scheduled = date(2026, 3, 4)
    injection = Injection(
        "P1", "Первый", ideal, scheduled_date=scheduled, tolerance=2
    )
    assert effective_date(injection) == scheduled
    metrics = compute_metrics([injection])
    assert metrics["load"] == {scheduled: 1}
    assert ideal not in metrics["load"]


def test_compute_metrics_empty() -> None:
    metrics = compute_metrics([])
    assert metrics == {
        "load": {},
        "max_load": 0,
        "avg_load": 0.0,
        "std_load": 0.0,
        "imbalance": 0.0,
    }


def test_compute_metrics_accepts_iterator() -> None:
    day = date(2026, 3, 2)
    injections = iter(
        [Injection("P1", "Первый", day), Injection("P2", "Второй", day)]
    )
    metrics = compute_metrics(injections)
    assert metrics["load"] == {day: 2}
    assert metrics["max_load"] == 2
    assert metrics["avg_load"] == pytest.approx(2.0)
    assert metrics["std_load"] == pytest.approx(0.0)
    assert metrics["imbalance"] == pytest.approx(0.0)


def test_is_feasible_cases() -> None:
    day = date(2026, 3, 2)
    assert is_feasible({}, 0) is True
    assert is_feasible({day: 8}, 8) is True
    assert is_feasible({day: 9}, 8) is False
    assert is_feasible({day: 1, day: 3}, 2) is False


@pytest.mark.parametrize("limit", [-1, True, 1.5, "8"])
def test_is_feasible_invalid_limit(limit: object) -> None:
    with pytest.raises(ValueError):
        is_feasible({}, limit)  # type: ignore[arg-type]


def test_build_schedule_matches_metrics() -> None:
    day = date(2026, 3, 2)
    injections = [
        Injection("P1", "Первый", day, scheduled_date=day),
        Injection("P2", "Второй", day, scheduled_date=day),
    ]
    schedule = build_schedule(injections)
    assert schedule.injections == injections
    assert schedule.load == {day: 2}
    assert schedule.max_load == 2
    assert schedule.avg_load == pytest.approx(2.0)
    assert schedule.std_load == pytest.approx(0.0)
