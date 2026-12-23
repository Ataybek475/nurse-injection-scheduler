"""Тесты CLI, загрузки JSON и вспомогательных функций."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from scheduler.cli import (
    build_demo_data,
    execute_algorithm,
    load_input_file,
    main,
    parse_input,
    resolve_week_start,
    run_prescriptions,
)
from scheduler.models import Injection, Prescription


def _tiny_payload() -> dict:
    return {
        "prescriptions": [
            {
                "patient_id": "P001",
                "patient_name": "Иванов И.И.",
                "start_date": "2026-03-02",
                "interval_days": 1,
                "injection_count": 4,
                "tolerance": 1,
            }
        ],
        "settings": {"max_per_day": 8, "week_start": "2026-03-02"},
    }


def _write_json(path: Path, payload: object) -> Path:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_parse_input_minimal_defaults() -> None:
    payload = {
        "prescriptions": [
            {
                "patient_id": "P001",
                "patient_name": "Иванов И.И.",
                "start_date": "2026-03-02",
                "interval_days": 2,
                "injection_count": 3,
            }
        ]
    }
    prescriptions, settings = parse_input(payload)
    assert len(prescriptions) == 1
    assert prescriptions[0].injection_count == 3
    assert prescriptions[0].calculated_end_date == date(2026, 3, 6)
    assert prescriptions[0].tolerance == 0
    assert settings == {"max_per_day": 8, "week_start": None}


def test_parse_input_legacy_end_computes_count() -> None:
    payload = {
        "prescriptions": [
            {
                "patient_id": "P001",
                "patient_name": "Иванов И.И.",
                "start": "2026-03-02",
                "end": "2026-03-05",
                "interval_days": 2,
            }
        ]
    }
    prescriptions, _ = parse_input(payload)
    assert prescriptions[0].start_date == date(2026, 3, 2)
    assert prescriptions[0].injection_count == 2
    assert prescriptions[0].calculated_end_date == date(2026, 3, 4)


def test_parse_input_with_settings() -> None:
    prescriptions, settings = parse_input(_tiny_payload())
    assert prescriptions[0].patient_id == "P001"
    assert settings["max_per_day"] == 8
    assert settings["week_start"] == date(2026, 3, 2)


@pytest.mark.parametrize(
    "payload, fragment",
    [
        ([], "Корневой элемент"),
        ({}, "prescriptions"),
        ({"prescriptions": {}}, "prescriptions"),
        ({"prescriptions": [{}]}, "Назначение #1"),
        ({"prescriptions": [], "settings": []}, "settings"),
        ({"prescriptions": [], "settings": {"max_per_day": 0}}, "max_per_day"),
        ({"prescriptions": [], "settings": {"max_per_day": True}}, "max_per_day"),
        ({"prescriptions": [], "settings": {"max_per_day": "8"}}, "max_per_day"),
        ({"prescriptions": [], "settings": {"week_start": 123}}, "week_start"),
        ({"prescriptions": [], "settings": {"week_start": "02.03.2026"}}, "week_start"),
    ],
)
def test_parse_input_errors(payload: object, fragment: str) -> None:
    with pytest.raises(ValueError, match=fragment):
        parse_input(payload)


def test_load_input_file_ok_and_errors(tmp_path) -> None:
    good = _write_json(tmp_path / "good.json", _tiny_payload())
    prescriptions, settings = load_input_file(good)
    assert len(prescriptions) == 1
    assert settings["max_per_day"] == 8

    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="Некорректный JSON"):
        load_input_file(broken)
    with pytest.raises(ValueError, match="Не удалось прочитать"):
        load_input_file(tmp_path / "missing.json")


def test_resolve_week_start() -> None:
    injections = [Injection("P1", "Иванов", date(2026, 3, 4))]
    assert resolve_week_start({"week_start": date(2026, 3, 9)}, injections) == date(2026, 3, 9)
    derived = resolve_week_start({"week_start": None}, injections)
    assert derived == date(2026, 3, 2)
    assert derived.weekday() == 0
    empty = resolve_week_start({"week_start": None}, [])
    assert empty.weekday() == 0


def test_execute_algorithm_variants() -> None:
    injections = [
        Injection(f"P{index}", "Иванов", date(2026, 3, 2), tolerance=1)
        for index in range(4)
    ]
    greedy, greedy_time = execute_algorithm(injections, "greedy", 8, 1.0)
    assert greedy is not None
    assert greedy_time >= 0
    exact, exact_time = execute_algorithm(injections, "exact", 8, 1.0)
    assert exact is not None
    assert exact.max_load <= greedy.max_load
    assert exact_time >= 0
    with pytest.raises(ValueError, match="Неизвестный алгоритм"):
        execute_algorithm(injections, "unknown", 8, 1.0)


def test_execute_algorithm_exact_ignores_guideline_limit() -> None:
    injections = [
        Injection(f"P{index}", "Иванов", date(2026, 3, 2), tolerance=0)
        for index in range(5)
    ]
    schedule, _ = execute_algorithm(injections, "exact", 3, 1.0)
    assert schedule is not None
    assert schedule.max_load == 5
    assert [item.scheduled_date for item in schedule.injections] == [date(2026, 3, 2)] * 5


def test_run_prescriptions_saves_prefixed_artifacts(tmp_path) -> None:
    prescriptions, settings = parse_input(_tiny_payload())
    result = run_prescriptions(
        prescriptions,
        settings,
        algorithm="greedy",
        output_dir=tmp_path,
        prefix="greedy_",
    )
    assert result.max_per_day == 8
    assert result.schedule.max_load >= 1
    assert result.paths["calendar"].name == "greedy_calendar.html"
    assert result.paths["ics"].name == "greedy_schedule.ics"
    assert result.paths["load_chart"].name == "greedy_load_chart.png"
    assert all(path.exists() for path in result.paths.values())


def test_run_prescriptions_overrides_and_errors(tmp_path) -> None:
    prescriptions, settings = parse_input(_tiny_payload())
    result = run_prescriptions(
        prescriptions,
        settings,
        algorithm="greedy",
        output_dir=tmp_path,
        max_per_day_override=2,
        time_limit_sec=0.5,
    )
    assert result.max_per_day == 2
    with pytest.raises(ValueError, match="max_per_day"):
        run_prescriptions(prescriptions, settings, "greedy", tmp_path, max_per_day_override=0)
    with pytest.raises(ValueError, match="time_limit_sec"):
        run_prescriptions(prescriptions, settings, "greedy", tmp_path, time_limit_sec=-1)

    many = [
        Prescription(f"P{index}", f"Пациент {index}", date(2026, 3, 2), 1, 1, 0)
        for index in range(5)
    ]
    # max_per_day=3 — только ориентир: все 5 уколов всё равно ставятся.
    result = run_prescriptions(
        many,
        {"max_per_day": 3, "week_start": None},
        "exact",
        tmp_path,
        time_limit_sec=0.5,
    )
    assert result.schedule.max_load == 5
    assert len(result.schedule.injections) == 5


def test_main_run_greedy_and_exact(tmp_path, capsys) -> None:
    input_path = _write_json(tmp_path / "input.json", _tiny_payload())
    greedy_out = tmp_path / "greedy"
    assert main(["run", "--input", str(input_path), "--algorithm", "greedy", "--output", str(greedy_out)]) == 0
    printed = capsys.readouterr().out
    assert "Расписание уколов" in printed
    assert "Метрики:" in printed
    assert "Ориентир высокой нагрузки" in printed
    assert "Конфликты" not in printed
    assert "Сохранённые файлы:" in printed
    assert (greedy_out / "calendar.html").exists()
    assert (greedy_out / "schedule.ics").exists()
    assert (greedy_out / "load_chart.png").exists()

    exact_out = tmp_path / "exact"
    code = main(
        [
            "run",
            "--input",
            str(input_path),
            "--algorithm",
            "exact",
            "--max-per-day",
            "8",
            "--time-limit",
            "2",
            "--output",
            str(exact_out),
        ]
    )
    assert code == 0
    assert "Время работы (exact)" in capsys.readouterr().out
    assert (exact_out / "calendar.html").exists()


def test_main_run_errors_exit_with_code_2(tmp_path, capsys) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{oops", encoding="utf-8")
    with pytest.raises(SystemExit) as exc_info:
        main(["run", "--input", str(bad), "--output", str(tmp_path / "out")])
    assert exc_info.value.code == 2
    assert "Ошибка:" in capsys.readouterr().err

    invalid_settings = _write_json(
        tmp_path / "invalid_settings.json",
        {
            "prescriptions": [
                {
                    "patient_id": "P1",
                    "patient_name": "Пациент",
                    "start_date": "2026-03-02",
                    "interval_days": 1,
                    "injection_count": 1,
                }
            ],
            "settings": {"max_per_day": 0},
        },
    )
    with pytest.raises(SystemExit) as exc_info:
        main(
            [
                "run",
                "--input",
                str(invalid_settings),
                "--output",
                str(tmp_path / "out2"),
            ]
        )
    assert exc_info.value.code == 2
    assert "max_per_day" in capsys.readouterr().err


def test_main_demo(tmp_path, capsys) -> None:
    out = tmp_path / "demo_out"
    assert main(["demo", "--output", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "Демо-данные сохранены" in printed
    assert "Расписание уколов" in printed
    assert (out / "demo_data.json").exists()
    assert (out / "calendar.html").exists()
    assert (out / "schedule.ics").exists()
    assert (out / "load_chart.png").exists()
    saved = json.loads((out / "demo_data.json").read_text(encoding="utf-8"))
    assert saved == build_demo_data()
    assert len(saved["prescriptions"]) == 9
    assert all("injection_count" in item for item in saved["prescriptions"])
    assert all("end" not in item for item in saved["prescriptions"])
    assert sum(item["injection_count"] for item in saved["prescriptions"]) == 82


def test_main_benchmark_real_small(tmp_path, capsys) -> None:
    out = tmp_path / "bench"
    code = main(
        [
            "benchmark",
            "--sizes",
            "6",
            "8",
            "--output",
            str(out),
            "--time-limit",
            "0.05",
        ]
    )
    assert code == 0
    printed = capsys.readouterr().out
    assert "greedy" in printed
    assert "exact" in printed
    rows = json.loads((out / "benchmark_results.json").read_text(encoding="utf-8"))
    assert [row["n_patients"] for row in rows] == [6, 8]
    assert (out / "complexity_chart.png").exists()


def test_main_benchmark_prints_dash_for_missing_exact(tmp_path, capsys, monkeypatch) -> None:
    fake_rows = [
        {
            "n_patients": 5,
            "n_injections": 12,
            "greedy_time": 0.001,
            "exact_time": 1.0,
            "greedy_max_load": 3,
            "exact_max_load": None,
            "exact_status": "timeout",
        }
    ]
    monkeypatch.setattr("scheduler.benchmark.run_benchmark", lambda **kwargs: fake_rows)
    assert main(["benchmark", "--output", str(tmp_path / "bench")]) == 0
    printed = capsys.readouterr().out
    assert "timeout" in printed
    assert "—" in printed


def test_main_benchmark_invalid_sizes(tmp_path, capsys) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["benchmark", "--sizes", "0", "--output", str(tmp_path / "bench")])
    assert exc_info.value.code == 2
    assert "Ошибка:" in capsys.readouterr().err
