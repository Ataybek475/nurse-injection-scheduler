"""Тесты модуля бенчмарка."""

from __future__ import annotations

import json

import pytest

from scheduler.benchmark import (
    _exact_status,
    generate_benchmark_prescriptions,
    load_benchmark_results,
    run_benchmark,
    run_single_benchmark,
    save_benchmark_results,
)


def test_generate_benchmark_prescriptions_is_deterministic() -> None:
    first = generate_benchmark_prescriptions(12, seed=42)
    second = generate_benchmark_prescriptions(12, seed=42)
    other = generate_benchmark_prescriptions(12, seed=43)
    assert first == second
    assert first != other
    assert len(first) == 12
    assert [item.patient_id for item in first] == [f"B{index:03d}" for index in range(1, 13)]
    assert all(item.start <= item.end for item in first)
    assert all(item.interval_days in (2, 3) for item in first)
    assert all(item.tolerance in (0, 1) for item in first)


@pytest.mark.parametrize("value", [0, -3, True, 2.5])
def test_generate_benchmark_prescriptions_validation(value: object) -> None:
    with pytest.raises(ValueError):
        generate_benchmark_prescriptions(value)  # type: ignore[arg-type]


def test_exact_status_helper() -> None:
    from scheduler.metrics import build_schedule

    schedule = build_schedule([])
    assert _exact_status(None, 1.0, 0.5) == "timeout"
    assert _exact_status(None, 0.1, 0.5) == "infeasible"
    assert _exact_status(schedule, 0.1, 0.5) == "ok"
    assert _exact_status(schedule, 0.5, 0.5) == "timeout"


def test_run_single_benchmark_structure() -> None:
    row = run_single_benchmark(5, time_limit_sec=0.05, max_per_day=20, seed=7)
    assert row["n_patients"] == 5
    assert row["n_injections"] > 0
    assert row["max_per_day"] == 20
    assert row["greedy_feasible"] is True
    assert row["greedy_conflicts"] == 0
    assert row["greedy_time"] >= 0
    assert row["exact_time"] >= 0
    assert row["greedy_max_load"] >= 1
    assert row["exact_status"] in {"ok", "timeout", "infeasible"}


@pytest.mark.parametrize(
    "kwargs",
    [
        {"time_limit_sec": -1, "max_per_day": 8},
        {"time_limit_sec": 1, "max_per_day": 0},
    ],
)
def test_run_single_benchmark_validation(kwargs: dict) -> None:
    with pytest.raises(ValueError):
        run_single_benchmark(5, **kwargs)


def test_save_and_load_results_roundtrip(tmp_path) -> None:
    rows = [{"n_patients": 5, "greedy_time": 0.01, "exact_time": 0.02}]
    path = save_benchmark_results(rows, tmp_path / "nested" / "benchmark_results.json")
    assert load_benchmark_results(path) == rows
    assert json.loads(path.read_text(encoding="utf-8")) == rows


def test_load_results_errors(tmp_path) -> None:
    with pytest.raises(ValueError, match="Не удалось прочитать"):
        load_benchmark_results(tmp_path / "missing.json")
    broken = tmp_path / "broken.json"
    broken.write_text("{bad", encoding="utf-8")
    with pytest.raises(ValueError, match="Некорректный JSON"):
        load_benchmark_results(broken)
    wrong = tmp_path / "wrong.json"
    wrong.write_text('{"n_patients": 5}', encoding="utf-8")
    with pytest.raises(ValueError, match="JSON-список"):
        load_benchmark_results(wrong)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"sizes": []},
        {"sizes": [5, 5]},
        {"sizes": [0]},
        {"sizes": [5, True]},
        {"sizes": [5], "time_limit_sec": -1},
        {"sizes": [5], "max_per_day": 0},
    ],
)
def test_run_benchmark_validation(tmp_path, kwargs: dict) -> None:
    with pytest.raises(ValueError):
        run_benchmark(output_dir=tmp_path, **kwargs)


def test_run_benchmark_creates_files(tmp_path) -> None:
    results = run_benchmark(
        sizes=[5, 6],
        output_dir=tmp_path / "bench",
        time_limit_sec=0.05,
        max_per_day=20,
        seed=11,
    )
    assert [row["n_patients"] for row in results] == [5, 6]
    saved = load_benchmark_results(tmp_path / "bench" / "benchmark_results.json")
    assert saved == results
    chart = tmp_path / "bench" / "complexity_chart.png"
    assert chart.exists()
    assert chart.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
