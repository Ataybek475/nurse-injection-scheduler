#!/usr/bin/env python3
"""Замерить время greedy и exact на случайных назначениях."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from scheduler.benchmark import (  # noqa: E402
    BENCHMARK_MAX_PER_DAY,
    BENCHMARK_SEED,
    BENCHMARK_TIME_LIMIT,
    DEFAULT_SIZES,
    run_benchmark,
)


def build_parser() -> argparse.ArgumentParser:
    """Парсер аргументов scripts/benchmark.py."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sizes",
        nargs="+",
        type=int,
        default=list(DEFAULT_SIZES),
        help="Число пациентов для каждого замера",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "output",
        help="Папка для benchmark_results.json и complexity_chart.png",
    )
    parser.add_argument(
        "--time-limit", type=float, default=BENCHMARK_TIME_LIMIT
    )
    parser.add_argument(
        "--max-per-day", type=int, default=BENCHMARK_MAX_PER_DAY
    )
    parser.add_argument("--seed", type=int, default=BENCHMARK_SEED)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Точка входа скрипта."""
    args = build_parser().parse_args(argv)
    results = run_benchmark(
        sizes=args.sizes,
        output_dir=args.output,
        time_limit_sec=args.time_limit,
        max_per_day=args.max_per_day,
        seed=args.seed,
    )
    output_results = args.output / "benchmark_results.json"
    root_results = ROOT / "benchmark_results.json"
    if output_results.resolve() != root_results.resolve():
        shutil.copyfile(output_results, root_results)

    print(
        f"{'n':>4} | {'уколов':>7} | {'greedy, с':>10} | {'exact, с':>10} | "
        f"{'greedy max':>10} | {'exact max':>9} | статус"
    )
    print("-" * 78)
    for row in results:
        exact_max = (
            "—" if row["exact_max_load"] is None else str(row["exact_max_load"])
        )
        print(
            f"{row['n_patients']:>4} | {row['n_injections']:>7} | "
            f"{row['greedy_time']:>10.4f} | {row['exact_time']:>10.4f} | "
            f"{row['greedy_max_load']:>10} | {exact_max:>9} | "
            f"{row['exact_status']}"
        )
    print(f"\nРезультаты: {output_results}")
    print(f"Копия в корне: {root_results}")
    print(f"График: {args.output / 'complexity_chart.png'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
