"""Тесты построения графиков."""

from __future__ import annotations

from datetime import date, timedelta

from scheduler.metrics import build_schedule
from scheduler.models import Injection
from scheduler.plots import plot_complexity, plot_load

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _png_ok(path) -> bool:
    data = path.read_bytes()
    return data.startswith(PNG_SIGNATURE) and len(data) > 1000


def _schedule():
    monday = date(2026, 3, 2)
    injections = [
        Injection("P1", "Первый", monday, scheduled_date=monday),
        Injection("P2", "Второй", monday, scheduled_date=monday),
        Injection("P3", "Третий", monday, scheduled_date=monday),
        Injection("P4", "Четвёртый", monday + timedelta(days=1), scheduled_date=monday + timedelta(days=2)),
    ]
    return build_schedule(injections)


def test_plot_load_creates_png(tmp_path) -> None:
    target = tmp_path / "nested" / "load_chart.png"
    path = plot_load(_schedule(), str(target), max_per_day=2)
    assert path == target
    assert _png_ok(path)


def test_plot_load_empty_schedule(tmp_path) -> None:
    path = plot_load(build_schedule([]), str(tmp_path / "empty.png"))
    assert _png_ok(path)


def test_plot_complexity_creates_png_with_statuses(tmp_path) -> None:
    results = [
        {
            "n_patients": 10,
            "greedy_time": 0.001,
            "exact_time": 0.002,
            "greedy_max_load": 3,
            "exact_max_load": 2,
            "exact_status": "ok",
        },
        {
            "n_patients": 20,
            "greedy_time": 0.002,
            "exact_time": 30.0,
            "greedy_max_load": 6,
            "exact_max_load": 4,
            "exact_status": "timeout",
        },
        {
            "n_patients": 30,
            "greedy_time": 0.003,
            "exact_time": 0.001,
            "greedy_max_load": 7,
            "exact_max_load": None,
            "exact_status": "infeasible",
        },
    ]
    path = plot_complexity(results, str(tmp_path / "complexity_chart.png"))
    assert _png_ok(path)


def test_plot_complexity_empty_results(tmp_path) -> None:
    path = plot_complexity([], str(tmp_path / "empty_complexity.png"))
    assert _png_ok(path)
