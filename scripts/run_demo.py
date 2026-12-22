#!/usr/bin/env python3
"""Запустить greedy и exact на demo_data.json и сравнить метрики."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from scheduler.cli import (  # noqa: E402
    execute_algorithm,
    load_input_file,
    resolve_week_start,
    save_artifacts,
)
from scheduler.generator import generate_all  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    """Парсер аргументов scripts/run_demo.py."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=ROOT / "examples" / "demo_data.json",
        help="Входной JSON с назначениями",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "output",
        help="Папка для календарей и графиков",
    )
    parser.add_argument("--max-per-day", type=int, default=None)
    parser.add_argument("--time-limit", type=float, default=30.0)
    return parser


def _print_metrics_row(
    name: str, schedule: object, elapsed: float, conflict_count: int
) -> None:
    """Напечатать строку сравнительной таблицы."""
    imbalance = schedule.max_load - schedule.avg_load  # type: ignore[attr-defined]
    print(
        f"{name:<8} | {schedule.max_load:>8} | {schedule.avg_load:>10.3f} | "
        f"{schedule.std_load:>8.3f} | {imbalance:>8.3f} | "
        f"{conflict_count:>9} | {elapsed:>9.4f}"
    )


def main(argv: list[str] | None = None) -> int:
    """Точка входа скрипта."""
    args = build_parser().parse_args(argv)
    prescriptions, settings = load_input_file(args.input)
    max_per_day = (
        settings["max_per_day"]
        if args.max_per_day is None
        else args.max_per_day
    )
    if max_per_day < 1:
        raise SystemExit("Ошибка: max_per_day должен быть >= 1")

    injections = generate_all(prescriptions)
    week_start = resolve_week_start(settings, injections)
    output = args.output
    output.mkdir(parents=True, exist_ok=True)

    greedy, greedy_time = execute_algorithm(
        injections, "greedy", max_per_day, args.time_limit
    )
    assert greedy is not None
    greedy_paths = save_artifacts(
        greedy, week_start, max_per_day, output, prefix="greedy_"
    )
    for key, canonical in (
        ("calendar", "calendar.html"),
        ("ics", "schedule.ics"),
        ("load_chart", "load_chart.png"),
    ):
        shutil.copyfile(greedy_paths[key], output / canonical)

    exact, exact_time = execute_algorithm(
        injections, "exact", max_per_day, args.time_limit
    )
    exact_paths = None
    if exact is not None:
        exact_paths = save_artifacts(
            exact, week_start, max_per_day, output, prefix="exact_"
        )

    print("Сравнение greedy и exact на demo_data.json")
    print(
        f"{'Алгоритм':<8} | {'max_load':>8} | {'avg_load':>10} | "
        f"{'std_load':>8} | {'imbal.':>8} | {'conflicts':>9} | "
        f"{'time, s':>9}"
    )
    print("-" * 78)
    _print_metrics_row(
        "greedy",
        greedy,
        greedy_time,
        sum(1 for item in greedy.injections if item.conflict),
    )
    if exact is None:
        print("exact    | допустимое расписание не найдено")
    else:
        _print_metrics_row(
            "exact",
            exact,
            exact_time,
            sum(1 for item in exact.injections if item.conflict),
        )
        if exact_time >= args.time_limit:
            print(
                "\nВнимание: exact достиг лимита времени; "
                "показано лучшее найденное расписание."
            )

    print(f"\nВсего уколов: {len(injections)} | лимит в день: {max_per_day}")
    print(f"Календарь greedy: {output / 'calendar.html'}")
    print(f"Календарь exact:  {output / 'exact_calendar.html'}")
    if exact_paths is not None:
        print(f"ICS exact:        {exact_paths['ics']}")
        print(f"График exact:     {exact_paths['load_chart']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
