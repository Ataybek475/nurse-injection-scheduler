#!/usr/bin/env python3
"""Построить load_chart.png и complexity_chart.png для презентации."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from scheduler.benchmark import load_benchmark_results  # noqa: E402
from scheduler.cli import (  # noqa: E402
    execute_algorithm,
    load_input_file,
    resolve_week_start,
)
from scheduler.generator import generate_all  # noqa: E402
from scheduler.plots import plot_complexity, plot_load  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    """Парсер аргументов scripts/make_plots.py."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--results",
        type=Path,
        default=None,
        help="Путь к benchmark_results.json",
    )
    parser.add_argument(
        "--demo",
        type=Path,
        default=ROOT / "examples" / "demo_data.json",
        help="JSON с демонстрационными назначениями для load_chart.png",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "output",
        help="Папка для графиков",
    )
    parser.add_argument(
        "--algorithm", choices=("greedy", "exact"), default="greedy"
    )
    parser.add_argument("--time-limit", type=float, default=30.0)
    parser.add_argument("--max-per-day", type=int, default=None)
    return parser


def _find_results(explicit: Path | None) -> Path:
    """Найти benchmark_results.json: явный путь, корень или output/."""
    if explicit is not None:
        return explicit
    candidates = [ROOT / "benchmark_results.json", ROOT / "output" / "benchmark_results.json"]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise SystemExit(
        "Ошибка: benchmark_results.json не найден. "
        "Сначала запустите scripts/benchmark.py."
    )


def main(argv: list[str] | None = None) -> int:
    """Точка входа скрипта."""
    args = build_parser().parse_args(argv)
    output = args.output
    output.mkdir(parents=True, exist_ok=True)

    results_path = _find_results(args.results)
    results = load_benchmark_results(results_path)
    complexity_path = plot_complexity(
        results, str(output / "complexity_chart.png")
    )

    prescriptions, settings = load_input_file(args.demo)
    injections = generate_all(prescriptions)
    week_start = resolve_week_start(settings, injections)
    max_per_day = (
        settings["max_per_day"]
        if args.max_per_day is None
        else args.max_per_day
    )
    schedule, _ = execute_algorithm(
        injections, args.algorithm, max_per_day, args.time_limit
    )
    if schedule is None:
        raise SystemExit(
            "Ошибка: алгоритм не нашёл допустимого расписания для load_chart.png"
        )
    load_path = plot_load(
        schedule,
        str(output / "load_chart.png"),
        max_per_day=max_per_day,
    )

    print(f"Данные бенчмарка: {results_path}")
    print(f"График нагрузки:  {load_path}")
    print(f"График сложности: {complexity_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
