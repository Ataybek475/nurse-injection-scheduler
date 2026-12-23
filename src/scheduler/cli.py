"""Командный интерфейс nurse-injection-scheduler (argparse)."""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Mapping, Sequence

from .calendar_view import DEFAULT_MAX_PER_DAY, to_html_calendar, to_ics, to_text_calendar
from .exact import exact_schedule
from .generator import generate_all
from .greedy import greedy_schedule
from .metrics import effective_date
from .models import Injection, Prescription, Schedule
from .plots import plot_load


@dataclass
class RunResult:
    """Результат одного запуска алгоритма и сохранённые файлы."""

    schedule: Schedule
    elapsed: float
    week_start: date
    max_per_day: int
    paths: dict[str, Path]


def build_demo_data() -> dict[str, Any]:
    """Вернуть встроенный демонстрационный набор из 9 пациентов (82 укола)."""
    return {
        "prescriptions": [
            {
                "patient_id": "P001",
                "patient_name": "Иванов И.И.",
                "start": "2026-03-03",
                "interval_days": 2,
                "injection_count": 7,
                "tolerance": 1,
            },
            {
                "patient_id": "P002",
                "patient_name": "Петрова А.С.",
                "start": "2026-03-03",
                "interval_days": 1,
                "injection_count": 11,
                "tolerance": 0,
            },
            {
                "patient_id": "P003",
                "patient_name": "Смирнов Д.В.",
                "start": "2026-03-03",
                "interval_days": 3,
                "injection_count": 5,
                "tolerance": 1,
            },
            {
                "patient_id": "P004",
                "patient_name": "Кузнецова Е.А.",
                "start": "2026-03-04",
                "interval_days": 2,
                "injection_count": 8,
                "tolerance": 1,
            },
            {
                "patient_id": "P005",
                "patient_name": "Соколов М.Н.",
                "start": "2026-03-05",
                "interval_days": 1,
                "injection_count": 15,
                "tolerance": 1,
            },
            {
                "patient_id": "P006",
                "patient_name": "Попова О.И.",
                "start": "2026-03-06",
                "interval_days": 3,
                "injection_count": 5,
                "tolerance": 0,
            },
            {
                "patient_id": "P007",
                "patient_name": "Лебедев К.П.",
                "start": "2026-03-03",
                "interval_days": 2,
                "injection_count": 10,
                "tolerance": 1,
            },
            {
                "patient_id": "P008",
                "patient_name": "Козлова Н.В.",
                "start": "2026-03-04",
                "interval_days": 1,
                "injection_count": 14,
                "tolerance": 1,
            },
            {
                "patient_id": "P009",
                "patient_name": "Новиков С.А.",
                "start": "2026-03-09",
                "interval_days": 2,
                "injection_count": 7,
                "tolerance": 0,
            },
        ],
        "settings": {"max_per_day": 8, "week_start": "2026-03-02"},
    }


def _parse_week_start(value: Any) -> date | None:
    """Разобрать необязательную дату начала недели из настроек."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("settings.week_start должен быть строкой YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(
            f"settings.week_start должен быть датой YYYY-MM-DD, получено {value!r}"
        ) from exc


def parse_input(data: Any) -> tuple[list[Prescription], dict[str, Any]]:
    """Разобрать и проверить данные входного JSON.

    Returns:
        Кортеж ``(назначения, настройки)``, где настройки содержат
        ``max_per_day`` (int) и ``week_start`` (date | None).

    Raises:
        ValueError: Если структура или значения JSON некорректны.
    """
    if not isinstance(data, Mapping):
        raise ValueError("Корневой элемент JSON должен быть объектом")
    raw_prescriptions = data.get("prescriptions")
    if not isinstance(raw_prescriptions, list):
        raise ValueError("Поле 'prescriptions' должно быть списком")

    prescriptions: list[Prescription] = []
    for index, item in enumerate(raw_prescriptions, start=1):
        try:
            prescriptions.append(Prescription.from_dict(item))
        except ValueError as exc:
            raise ValueError(f"Назначение #{index}: {exc}") from exc

    raw_settings = data.get("settings", {})
    if not isinstance(raw_settings, Mapping):
        raise ValueError("Поле 'settings' должно быть объектом")
    # max_per_day необязателен: это только ориентир для подсветки нагрузки.
    max_per_day = raw_settings.get("max_per_day", DEFAULT_MAX_PER_DAY)
    if (
        isinstance(max_per_day, bool)
        or not isinstance(max_per_day, int)
        or max_per_day < 1
    ):
        raise ValueError("settings.max_per_day должен быть целым числом >= 1")
    week_start = _parse_week_start(raw_settings.get("week_start"))
    return prescriptions, {"max_per_day": max_per_day, "week_start": week_start}


def load_input_file(path: str | Path) -> tuple[list[Prescription], dict[str, Any]]:
    """Прочитать входной JSON-файл и разобрать его через :func:`parse_input`."""
    source = Path(path)
    try:
        text = source.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"Не удалось прочитать файл {source}: {exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Некорректный JSON в файле {source}: "
            f"строка {exc.lineno}, столбец {exc.colno}: {exc.msg}"
        ) from exc
    return parse_input(data)


def resolve_week_start(
    settings: Mapping[str, Any], injections: Sequence[Injection]
) -> date:
    """Взять ``week_start`` из настроек или понедельник первого укола."""
    configured = settings.get("week_start")
    if isinstance(configured, date):
        return configured
    days = [effective_date(injection) for injection in injections]
    anchor = min(days) if days else date.today()
    return anchor - timedelta(days=anchor.weekday())


def execute_algorithm(
    injections: Sequence[Injection],
    algorithm: str,
    max_per_day: int,
    time_limit_sec: float,
) -> tuple[Schedule | None, float]:
    """Запустить выбранный алгоритм и вернуть расписание и время работы."""
    started = time.perf_counter()
    if algorithm == "greedy":
        schedule: Schedule | None = greedy_schedule(injections, max_per_day)
    elif algorithm == "exact":
        schedule = exact_schedule(
            injections, max_per_day=max_per_day, time_limit_sec=time_limit_sec
        )
    else:
        raise ValueError(f"Неизвестный алгоритм: {algorithm}")
    return schedule, time.perf_counter() - started


def save_artifacts(
    schedule: Schedule,
    week_start: date,
    max_per_day: int,
    output_dir: str | Path,
    prefix: str = "",
) -> dict[str, Path]:
    """Сохранить HTML-календарь, ICS и график нагрузки."""
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    return {
        "calendar": to_html_calendar(
            schedule,
            week_start,
            str(output / f"{prefix}calendar.html"),
            max_per_day=max_per_day,
        ),
        "ics": to_ics(schedule, str(output / f"{prefix}schedule.ics")),
        "load_chart": plot_load(
            schedule,
            str(output / f"{prefix}load_chart.png"),
            max_per_day=max_per_day,
        ),
    }


def run_prescriptions(
    prescriptions: Sequence[Prescription],
    settings: Mapping[str, Any],
    algorithm: str,
    output_dir: str | Path,
    max_per_day_override: int | None = None,
    time_limit_sec: float = 30.0,
    prefix: str = "",
) -> RunResult:
    """Полный конвейер: генерация уколов, алгоритм, сохранение артефактов."""
    max_per_day = (
        settings["max_per_day"]
        if max_per_day_override is None
        else max_per_day_override
    )
    if (
        isinstance(max_per_day, bool)
        or not isinstance(max_per_day, int)
        or max_per_day < 1
    ):
        raise ValueError("max_per_day должен быть целым числом >= 1")
    if time_limit_sec < 0:
        raise ValueError("time_limit_sec не может быть отрицательным")

    injections = generate_all(prescriptions)
    week_start = resolve_week_start(settings, injections)
    schedule, elapsed = execute_algorithm(
        injections, algorithm, max_per_day, time_limit_sec
    )
    if schedule is None:
        raise ValueError(
            f"Алгоритм '{algorithm}' не нашёл допустимого расписания "
            f"при max_per_day={max_per_day} и лимите {time_limit_sec} с"
        )
    paths = save_artifacts(
        schedule, week_start, max_per_day, output_dir, prefix=prefix
    )
    return RunResult(
        schedule=schedule,
        elapsed=elapsed,
        week_start=week_start,
        max_per_day=max_per_day,
        paths=paths,
    )


def format_metrics_text(result: RunResult, algorithm: str) -> str:
    """Текстовая сводка метрик для консоли."""
    schedule = result.schedule
    imbalance = schedule.max_load - schedule.avg_load
    return "\n".join(
        [
            "Метрики:",
            f"  Всего уколов: {len(schedule.injections)}",
            f"  Максимальная нагрузка: {schedule.max_load}",
            f"  Средняя нагрузка: {schedule.avg_load:.3f}",
            f"  Стандартное отклонение: {schedule.std_load:.3f}",
            f"  Неравномерность (max - avg): {imbalance:.3f}",
            f"  Ориентир высокой нагрузки в день: {result.max_per_day} (не ограничение)",
            f"  Время работы ({algorithm}): {result.elapsed:.4f} с",
        ]
    )


def echo_result(
    result: RunResult, algorithm: str, time_limit_sec: float
) -> None:
    """Напечатать календарь, метрики и список сохранённых файлов."""
    print(to_text_calendar(result.schedule, result.week_start))
    print()
    print(format_metrics_text(result, algorithm))
    if algorithm == "exact" and result.elapsed >= time_limit_sec:
        print(
            "Внимание: достигнут лимит времени. "
            "Показано лучшее найденное расписание."
        )
    print()
    print("Сохранённые файлы:")
    for label, path in result.paths.items():
        print(f"  {label}: {path}")


def cmd_run(args: argparse.Namespace) -> int:
    """Обработчик команды ``run``."""
    prescriptions, settings = load_input_file(args.input_path)
    result = run_prescriptions(
        prescriptions,
        settings,
        algorithm=args.algorithm,
        output_dir=args.output,
        max_per_day_override=args.max_per_day,
        time_limit_sec=args.time_limit,
    )
    echo_result(result, args.algorithm, args.time_limit)
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    """Обработчик команды ``demo``: создать данные и запустить расчёт."""
    data = build_demo_data()
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    demo_path = output / "demo_data.json"
    demo_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Демо-данные сохранены: {demo_path}")
    prescriptions, settings = parse_input(data)
    result = run_prescriptions(
        prescriptions,
        settings,
        algorithm=args.algorithm,
        output_dir=output,
        max_per_day_override=args.max_per_day,
        time_limit_sec=args.time_limit,
    )
    echo_result(result, args.algorithm, args.time_limit)
    return 0


def cmd_benchmark(args: argparse.Namespace) -> int:
    """Обработчик команды ``benchmark``."""
    from .benchmark import run_benchmark

    results = run_benchmark(
        sizes=args.sizes,
        output_dir=args.output,
        time_limit_sec=args.time_limit,
        max_per_day=args.max_per_day,
    )
    print(
        f"{'n':>4} | {'уколов':>7} | {'greedy, с':>10} | {'exact, с':>10} | "
        f"{'greedy max':>10} | {'exact max':>9} | статус"
    )
    print("-" * 78)
    for row in results:
        exact_max = "—" if row["exact_max_load"] is None else str(row["exact_max_load"])
        print(
            f"{row['n_patients']:>4} | {row['n_injections']:>7} | "
            f"{row['greedy_time']:>10.4f} | {row['exact_time']:>10.4f} | "
            f"{row['greedy_max_load']:>10} | {exact_max:>9} | {row['exact_status']}"
        )
    output = Path(args.output)
    print()
    print(f"Результаты: {output / 'benchmark_results.json'}")
    print(f"График сложности: {output / 'complexity_chart.png'}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Собрать парсер аргументов командной строки."""
    parser = argparse.ArgumentParser(
        prog="python -m scheduler",
        description="Равномерное распределение уколов по дням для медсестры.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Запустить расчёт по JSON")
    run_parser.add_argument("--input", dest="input_path", required=True, type=Path)
    run_parser.add_argument(
        "--algorithm", choices=("greedy", "exact"), default="greedy"
    )
    run_parser.add_argument("--max-per-day", type=int, default=None)
    run_parser.add_argument("--time-limit", type=float, default=30.0)
    run_parser.add_argument("--output", type=Path, default=Path("output"))
    run_parser.set_defaults(handler=cmd_run)

    demo_parser = subparsers.add_parser(
        "demo", help="Сгенерировать демо-данные и запустить расчёт"
    )
    demo_parser.add_argument(
        "--algorithm", choices=("greedy", "exact"), default="greedy"
    )
    demo_parser.add_argument("--max-per-day", type=int, default=None)
    demo_parser.add_argument("--time-limit", type=float, default=30.0)
    demo_parser.add_argument("--output", type=Path, default=Path("output"))
    demo_parser.set_defaults(handler=cmd_demo)

    benchmark_parser = subparsers.add_parser(
        "benchmark", help="Замерить время greedy и exact"
    )
    benchmark_parser.add_argument(
        "--sizes", nargs="+", type=int, default=[10, 20, 30, 40, 50]
    )
    benchmark_parser.add_argument("--time-limit", type=float, default=30.0)
    benchmark_parser.add_argument("--max-per-day", type=int, default=20)
    benchmark_parser.add_argument("--output", type=Path, default=Path("output"))
    benchmark_parser.set_defaults(handler=cmd_benchmark)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Точка входа CLI: разобрать аргументы и выполнить команду."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except ValueError as exc:
        parser.exit(2, f"Ошибка: {exc}\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
