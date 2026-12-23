"""Бенчмарк жадного и точного алгоритмов на случайных назначениях."""

from __future__ import annotations

import json
import random
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Iterable, Sequence

from .exact import exact_schedule
from .generator import generate_all
from .greedy import greedy_schedule
from .metrics import is_feasible
from .models import Prescription, Schedule
from .plots import plot_complexity

BENCHMARK_START = date(2026, 3, 2)
BENCHMARK_SEED = 33
DEFAULT_SIZES = (10, 20, 30, 40, 50)
BENCHMARK_MAX_PER_DAY = 20
BENCHMARK_TIME_LIMIT = 30.0


def generate_benchmark_prescriptions(
    n_patients: int, seed: int = BENCHMARK_SEED
) -> list[Prescription]:
    """Сгенерировать детерминированный набор случайных назначений.

    Период начинается 2 марта 2026 года. Пациенты стартуют в разные дни,
    получают курсы разной длины, интервалы 2 или 3 дня и допуск 0 или 1.
    """
    if isinstance(n_patients, bool) or not isinstance(n_patients, int):
        raise ValueError("n_patients должен быть целым числом")
    if n_patients < 1:
        raise ValueError("n_patients должен быть >= 1")

    rng = random.Random(seed + n_patients)
    prescriptions: list[Prescription] = []
    for index in range(n_patients):
        start = BENCHMARK_START + timedelta(days=rng.randint(0, 21))
        span = rng.choice((6, 8))
        interval = rng.choice((2, 2, 3))
        tolerance = rng.choice((0, 1, 1))
        prescriptions.append(
            Prescription(
                patient_id=f"B{index + 1:03d}",
                patient_name=f"Пациент {index + 1:03d}",
                start_date=start,
                interval_days=interval,
                injection_count=span // interval + 1,
                tolerance=tolerance,
            )
        )
    return prescriptions


def _exact_status(
    schedule: Schedule | None, elapsed: float, time_limit_sec: float
) -> str:
    """Определить статус точного поиска: ok, timeout или infeasible."""
    if schedule is None:
        return "timeout" if elapsed >= time_limit_sec else "infeasible"
    return "timeout" if elapsed >= time_limit_sec else "ok"


def run_single_benchmark(
    n_patients: int,
    time_limit_sec: float = BENCHMARK_TIME_LIMIT,
    max_per_day: int = BENCHMARK_MAX_PER_DAY,
    seed: int = BENCHMARK_SEED,
) -> dict[str, Any]:
    """Замерить greedy и exact на одном размере задачи."""
    if time_limit_sec < 0:
        raise ValueError("time_limit_sec не может быть отрицательным")
    if max_per_day < 1:
        raise ValueError("max_per_day должен быть >= 1")

    prescriptions = generate_benchmark_prescriptions(n_patients, seed)
    injections = generate_all(prescriptions)

    greedy_started = time.perf_counter()
    greedy = greedy_schedule(injections, max_per_day)
    greedy_elapsed = time.perf_counter() - greedy_started

    exact_started = time.perf_counter()
    exact = exact_schedule(
        injections, max_per_day=max_per_day, time_limit_sec=time_limit_sec
    )
    exact_elapsed = time.perf_counter() - exact_started

    return {
        "n_patients": n_patients,
        "n_injections": len(injections),
        "max_per_day": max_per_day,
        "greedy_time": round(greedy_elapsed, 6),
        "exact_time": round(exact_elapsed, 6),
        "greedy_max_load": greedy.max_load,
        "exact_max_load": None if exact is None else exact.max_load,
        "greedy_feasible": is_feasible(greedy.load, max_per_day),
        "greedy_conflicts": sum(
            1 for injection in greedy.injections if injection.conflict
        ),
        "exact_status": _exact_status(exact, exact_elapsed, time_limit_sec),
    }


def save_benchmark_results(
    results: Iterable[dict[str, Any]], path: str | Path
) -> Path:
    """Сохранить результаты бенчмарка в JSON."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = list(results)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return target


def load_benchmark_results(path: str | Path) -> list[dict[str, Any]]:
    """Прочитать и проверить JSON с результатами бенчмарка."""
    source = Path(path)
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"Не удалось прочитать файл {source}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Некорректный JSON в файле {source}: {exc.msg}") from exc
    if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
        raise ValueError("Ожидался JSON-список объектов с результатами")
    return data


def run_benchmark(
    sizes: Sequence[int] = DEFAULT_SIZES,
    output_dir: str | Path = "output",
    time_limit_sec: float = BENCHMARK_TIME_LIMIT,
    max_per_day: int = BENCHMARK_MAX_PER_DAY,
    seed: int = BENCHMARK_SEED,
) -> list[dict[str, Any]]:
    """Запустить бенчмарк, сохранить JSON и построить график сложности."""
    if not sizes:
        raise ValueError("Список размеров не может быть пустым")
    if any(isinstance(size, bool) or not isinstance(size, int) or size < 1 for size in sizes):
        raise ValueError("Все размеры должны быть целыми числами >= 1")
    if len(set(sizes)) != len(sizes):
        raise ValueError("Размеры задач не должны повторяться")

    results = [
        run_single_benchmark(
            n_patients=size,
            time_limit_sec=time_limit_sec,
            max_per_day=max_per_day,
            seed=seed,
        )
        for size in sizes
    ]
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    save_benchmark_results(results, output / "benchmark_results.json")
    plot_complexity(results, str(output / "complexity_chart.png"))
    return results
