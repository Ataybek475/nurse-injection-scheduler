"""Точный поиск расписания с возвратом (branch and bound).

Цель — минимизировать максимальную нагрузку на день при ограничении
``load[day] <= max_per_day``. Перебор использует MRV-порядок уколов,
сортировку вариантов по нагрузке и отсечение по лучшему найденному
значению ``max_load``. Поиск ограничен по времени.
"""

from __future__ import annotations

import math
import time
from dataclasses import replace
from datetime import date, timedelta
from typing import Iterable

from .greedy import DEFAULT_MAX_PER_DAY, greedy_schedule
from .metrics import build_schedule, is_feasible
from .models import Injection, Schedule


class _SearchTimeout(Exception):
    """Внутренний сигнал: истекло время поиска."""


class _OptimalFound(Exception):
    """Внутренний сигнал: достигнута нижняя оценка, поиск можно прекратить."""


def _window(injection: Injection) -> list[date]:
    """Список допустимых дней укола с учётом tolerance."""
    return [
        injection.ideal_date + timedelta(days=offset)
        for offset in range(-injection.tolerance, injection.tolerance + 1)
    ]


def _mrv_key(injection: Injection) -> tuple[int, date, str, str]:
    """Ключ MRV: сначала уколы с наименьшим числом вариантов."""
    return (
        2 * injection.tolerance + 1,
        injection.ideal_date,
        injection.patient_id,
        injection.patient_name,
    )


class _BacktrackingSearch:
    """Состояние и рекурсивный поиск для одной задачи."""

    def __init__(
        self,
        injections: list[Injection],
        windows: list[list[date]],
        max_per_day: int,
        lower_bound: int,
        deadline: float,
    ) -> None:
        self.injections = injections
        self.windows = windows
        self.window_keys = [tuple(window) for window in windows]
        self.previous_same = self._previous_same(windows)
        self.n = len(injections)
        self.max_per_day = max_per_day
        self.lower_bound = lower_bound
        self.deadline = deadline
        self.load: dict[date, int] = {}
        self.assignment: list[date | None] = [None] * self.n
        self.best_max = max_per_day + 1
        self.best_schedule: Schedule | None = None
        self.best_assignment: list[date] | None = None

    @staticmethod
    def _previous_same(windows: list[list[date]]) -> list[int | None]:
        """Для одинаковых окон вернуть индекс предыдущего такого же укола."""
        previous: list[int | None] = [None] * len(windows)
        for index in range(1, len(windows)):
            if windows[index] == windows[index - 1]:
                previous[index] = index - 1
        return previous

    def seed(self, schedule: Schedule) -> None:
        """Взять допустимое жадное расписание как начальную верхнюю оценку."""
        self.best_schedule = schedule
        self.best_max = schedule.max_load

    def _check_time(self) -> None:
        if time.monotonic() >= self.deadline:
            raise _SearchTimeout

    def run(self) -> None:
        """Запустить поиск и перехватить внутренние сигналы остановки."""
        try:
            self._search(list(range(self.n)), 0)
        except (_SearchTimeout, _OptimalFound):
            return

    def _forward_check(self, remaining: list[int], capacity: int) -> bool:
        """Проверить, что в каждом окне хватает свободных мест для его уколов."""
        needs: dict[tuple[date, ...], int] = {}
        for index in remaining:
            key = self.window_keys[index]
            needs[key] = needs.get(key, 0) + 1
        for window, count in needs.items():
            free = sum(
                capacity - self.load.get(day, 0)
                for day in window
            )
            if count > free:
                return False
        return True

    def _options(self, index: int, capacity: int) -> list[date]:
        """Допустимые дни укола с учётом симметрии и текущей нагрузки."""
        previous = self.previous_same[index]
        min_day = self.assignment[previous] if previous is not None else None
        options = [
            day
            for day in self.windows[index]
            if self.load.get(day, 0) < capacity
            and (min_day is None or day >= min_day)
        ]
        ideal = self.injections[index].ideal_date
        options.sort(
            key=lambda day: (
                self.load.get(day, 0),
                abs((day - ideal).days),
                day,
            )
        )
        return options

    def _search(self, remaining: list[int], current_max: int) -> None:
        """Рекурсивно перебрать назначения в статическом MRV-порядке."""
        self._check_time()
        if current_max >= self.best_max:
            return
        if not remaining:
            self._record(current_max)
            return

        capacity = min(self.max_per_day, self.best_max - 1)
        if not self._forward_check(remaining, capacity):
            return

        index = remaining[0]
        rest = remaining[1:]
        for day in self._options(index, capacity):
            self._check_time()
            new_load = self.load.get(day, 0) + 1
            if new_load > capacity or new_load >= self.best_max:
                continue
            self.load[day] = new_load
            self.assignment[index] = day
            self._search(rest, max(current_max, new_load))
            self._restore(day, index)

    def _restore(self, day: date, index: int) -> None:
        """Откатить назначение после возврата из рекурсии."""
        remaining_load = self.load[day] - 1
        if remaining_load:
            self.load[day] = remaining_load
        else:
            del self.load[day]
        self.assignment[index] = None

    def _record(self, current_max: int) -> None:
        """Запомнить полное назначение, если оно лучше текущего лучшего."""
        self.best_max = current_max
        self.best_assignment = [
            day for day in self.assignment if day is not None
        ]
        self.best_schedule = None
        if self.best_max <= self.lower_bound:
            raise _OptimalFound

    def result(self) -> Schedule | None:
        """Вернуть лучшее найденное расписание или ``None``."""
        if self.best_assignment is not None:
            scheduled = [
                replace(injection, scheduled_date=day, conflict=False)
                for injection, day in zip(self.injections, self.best_assignment)
            ]
            return build_schedule(scheduled)
        return self.best_schedule


def exact_schedule(
    injections: Iterable[Injection],
    max_per_day: int = DEFAULT_MAX_PER_DAY,
    time_limit_sec: float = 30.0,
) -> Schedule | None:
    """Найти расписание с минимально возможным ``max_load``.

    Поиск с возвратом перебирает допустимые дни в окнах ``tolerance``.
    Уколы упорядочиваются по MRV (числу вариантов), варианты дня — по
    текущей нагрузке. Ветви, которые не могут улучшить лучший найденный
    ``max_load``, отсекаются. Жадное допустимое решение используется как
    начальная верхняя оценка. Одинаковые окна назначаются в неубывающем
    порядке дней, чтобы не перебирать симметричные варианты.

    Args:
        injections: Уколы для планирования.
        max_per_day: Жёсткий максимум уколов в день (>= 1).
        time_limit_sec: Лимит времени поиска в секундах (>= 0).

    Returns:
        Оптимальное расписание, лучшее найденное при тайм-ауте или ``None``,
        если допустимое расписание не найдено.

    Raises:
        ValueError: При некорректных ``max_per_day``, ``time_limit_sec``
            или отрицательном ``tolerance``.
    """
    if isinstance(max_per_day, bool) or not isinstance(max_per_day, int):
        raise ValueError("max_per_day должен быть целым числом")
    if max_per_day < 1:
        raise ValueError("max_per_day должен быть >= 1")
    if time_limit_sec < 0:
        raise ValueError("time_limit_sec не может быть отрицательным")

    items = list(injections)
    if any(item.tolerance < 0 for item in items):
        raise ValueError("tolerance не может быть отрицательным")
    if not items:
        return build_schedule([])

    deadline = time.monotonic() + time_limit_sec
    ordered = sorted(items, key=_mrv_key)
    windows = [_window(item) for item in ordered]
    union_days = {day for window in windows for day in window}
    lower_bound = max(1, math.ceil(len(ordered) / len(union_days)))

    search = _BacktrackingSearch(
        injections=ordered,
        windows=windows,
        max_per_day=max_per_day,
        lower_bound=lower_bound,
        deadline=deadline,
    )
    greedy = greedy_schedule(items, max_per_day)
    if is_feasible(greedy.load, max_per_day):
        search.seed(greedy)
        if greedy.max_load <= lower_bound:
            return greedy

    search.run()
    return search.result()
