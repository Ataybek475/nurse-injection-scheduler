"""Жадный алгоритм балансировки нагрузки по дням.

Жёсткого лимита уколов в день нет: ``max_per_day`` остаётся только
необязательным ориентиром для подсветки высокой нагрузки. Цель алгоритма —
сделать расписание максимально равномерным: укол ставится в наименее
загруженный день окна. Два укола одного пациента в один день запрещены.
"""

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


def _free_candidates(
    ideal_date: date, tolerance: int, busy: set[date]
) -> list[date]:
    """Дни окна, свободные у пациента; если заняты все — ближайшие свободные."""
    candidates = [
        day for day in _candidate_days(ideal_date, tolerance) if day not in busy
    ]
    if candidates:
        return candidates
    offset = tolerance + 1
    while True:
        extra = [
            day
            for day in (
                ideal_date - timedelta(days=offset),
                ideal_date + timedelta(days=offset),
            )
            if day not in busy
        ]
        if extra:
            return extra
        offset += 1


def greedy_schedule(
    injections: Iterable[Injection],
    max_per_day: int = DEFAULT_MAX_PER_DAY,
    fixed: Iterable[Injection] | None = None,
) -> Schedule:
    """Распределить уколы жадно, выбирая наименее загруженный день окна.

    Уколы обрабатываются в порядке возрастания идеальной даты. При равной
    нагрузке выбирается день ближе к идеальной дате, затем более ранний.
    Укол никогда не отклоняется: если все дни окна уже заняты, выбирается
    наименее загруженный допустимый день. Флаг ``conflict`` всегда ``False``.

    Два укола одного пациента не ставятся в один день: занятые пациентом
    дни исключаются из выбора (при необходимости окно расширяется до
    ближайшего свободного дня пациента).

    Args:
        injections: Уколы, полученные из назначений.
        max_per_day: Необязательный ориентир высокой нагрузки (>= 1);
            на выбор дня не влияет.
        fixed: Уже выполненные уколы, которые остаются на своей дате и
            учитываются как занятая нагрузка и занятые дни пациента.

    Returns:
        Расписание с копиями уколов ``injections`` и заполненными
        ``scheduled_date``.
    """
    if isinstance(max_per_day, bool) or not isinstance(max_per_day, int):
        raise ValueError("max_per_day должен быть целым числом")
    if max_per_day < 1:
        raise ValueError("max_per_day должен быть >= 1")

    load: dict[date, int] = defaultdict(int)
    patient_days: dict[str, set[date]] = defaultdict(set)
    for item in fixed or ():
        if item.tolerance < 0:
            raise ValueError("tolerance не может быть отрицательным")
        day = item.scheduled_date or item.ideal_date
        load[day] += 1
        patient_days[item.patient_id].add(day)

    ordered = sorted(list(injections), key=lambda injection: injection.ideal_date)
    scheduled: list[Injection] = []

    for injection in ordered:
        if injection.tolerance < 0:
            raise ValueError("tolerance не может быть отрицательным")
        busy = patient_days[injection.patient_id]
        candidates = _free_candidates(
            injection.ideal_date, injection.tolerance, busy
        )
        chosen = min(
            candidates,
            key=lambda day: (
                load[day],
                abs((day - injection.ideal_date).days),
                day,
            ),
        )
        load[chosen] += 1
        busy.add(chosen)
        scheduled.append(
            replace(
                injection,
                scheduled_date=chosen,
                conflict=False,
            )
        )

    return build_schedule(scheduled)
