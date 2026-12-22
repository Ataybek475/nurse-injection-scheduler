"""Метрики нагрузки и проверка допустимости расписания."""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date
from typing import Any, Iterable, Mapping

from .models import Injection, Schedule


def effective_date(injection: Injection) -> date:
    """Вернуть дату укола: фактическую, а если её нет — идеальную."""
    return (
        injection.scheduled_date
        if injection.scheduled_date is not None
        else injection.ideal_date
    )


def compute_metrics(injections: Iterable[Injection]) -> dict[str, Any]:
    """Посчитать нагрузку по дням и её статистические метрики.

    Средняя нагрузка и стандартное отклонение считаются по дням, в которые
    есть хотя бы один укол. Для пустого списка все метрики равны нулю.

    Returns:
        Словарь с ключами ``load``, ``max_load``, ``avg_load``, ``std_load``
        и ``imbalance`` (``max_load - avg_load``).
    """
    counts: dict[date, int] = defaultdict(int)
    for injection in injections:
        counts[effective_date(injection)] += 1

    load = dict(sorted(counts.items()))
    if not load:
        return {
            "load": {},
            "max_load": 0,
            "avg_load": 0.0,
            "std_load": 0.0,
            "imbalance": 0.0,
        }

    values = list(load.values())
    total = sum(values)
    avg_load = total / len(values)
    variance = sum((value - avg_load) ** 2 for value in values) / len(values)
    max_load = max(values)
    return {
        "load": load,
        "max_load": max_load,
        "avg_load": avg_load,
        "std_load": math.sqrt(variance),
        "imbalance": max_load - avg_load,
    }


def is_feasible(load: Mapping[date, int], max_per_day: int) -> bool:
    """Проверить, что нагрузка ни в один день не превышает лимит.

    Args:
        load: Число уколов по датам.
        max_per_day: Допустимый максимум уколов в день (>= 0).

    Raises:
        ValueError: Если ``max_per_day`` отрицателен или не является целым.
    """
    if isinstance(max_per_day, bool) or not isinstance(max_per_day, int):
        raise ValueError("max_per_day должен быть целым числом")
    if max_per_day < 0:
        raise ValueError("max_per_day не может быть отрицательным")
    return all(count <= max_per_day for count in load.values())


def build_schedule(injections: Iterable[Injection]) -> Schedule:
    """Собрать объект :class:`Schedule` из списка уколов с датами."""
    items = list(injections)
    metrics = compute_metrics(items)
    return Schedule(
        injections=items,
        load=metrics["load"],
        max_load=metrics["max_load"],
        avg_load=metrics["avg_load"],
        std_load=metrics["std_load"],
    )
