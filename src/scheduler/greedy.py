"""Жадный алгоритм балансировки нагрузки по дням."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from datetime import date, timedelta
from typing import Iterable

from .metrics import build_schedule
from .models import Injection, Schedule

DEFAULT_MAX_PER_DAY = 8


def _candidate_days(ideal_date: date, tolerance: int) -> list[date]:
    """Вернуть все дни окна ``[ideal - tolerance, ideal + tolerance]``."""
    return [
        ideal_date + timedelta(days=offset)
        for offset in range(-tolerance, tolerance + 1)
    ]


def greedy_schedule(
    injections: Iterable[Injection], max_per_day: int = DEFAULT_MAX_PER_DAY
) -> Schedule:
    """Распределить уколы жадно, выбирая наименее загруженный день окна.

    Уколы обрабатываются в порядке возрастания идеальной даты. При равной
    нагрузке выбирается день ближе к идеальной дате, затем более ранний.
    Если все дни окна уже загружены до ``max_per_day`` и выше, укол всё
    равно ставится в день с минимальной нагрузкой, но получает
    ``conflict=True``.

    Args:
        injections: Уколы, полученные из назначений.
        max_per_day: Желаемый максимум уколов в день (>= 1).

    Returns:
        Расписание с копиями уколов и заполненными ``scheduled_date``.
    """
    if isinstance(max_per_day, bool) or not isinstance(max_per_day, int):
        raise ValueError("max_per_day должен быть целым числом")
    if max_per_day < 1:
        raise ValueError("max_per_day должен быть >= 1")

    ordered = sorted(list(injections), key=lambda injection: injection.ideal_date)
    load: dict[date, int] = defaultdict(int)
    scheduled: list[Injection] = []

    for injection in ordered:
        if injection.tolerance < 0:
            raise ValueError("tolerance не может быть отрицательным")
        candidates = _candidate_days(injection.ideal_date, injection.tolerance)
        chosen = min(
            candidates,
            key=lambda day: (
                load[day],
                abs((day - injection.ideal_date).days),
                day,
            ),
        )
        conflict = load[chosen] >= max_per_day
        load[chosen] += 1
        scheduled.append(
            replace(
                injection,
                scheduled_date=chosen,
                conflict=conflict,
            )
        )

    return build_schedule(scheduled)
