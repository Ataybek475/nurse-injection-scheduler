"""Графики нагрузки и сложности алгоритмов (matplotlib, Agg)."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any, Iterable

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker as mticker  # noqa: E402

from .metrics import effective_date  # noqa: E402
from .models import Schedule  # noqa: E402

DEFAULT_MAX_PER_DAY = 8
DPI = 150


def _save_figure(fig: Any, filename: str) -> Path:
    """Сохранить figure в PNG с dpi=150 и закрыть её."""
    path = Path(filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=DPI, bbox_inches="tight")
    plt.close(fig)
    return path


def plot_load(
    schedule: Schedule,
    filename: str = "load_chart.png",
    max_per_day: int = DEFAULT_MAX_PER_DAY,
) -> Path:
    """Построить столбчатую диаграмму нагрузки по датам.

    Дни выше ориентира (``load > max_per_day``) выделяются оранжевым.
    Показаны горизонтальные линии средней нагрузки и ориентира нагрузки.
    """
    scheduled_days = sorted(
        {effective_date(injection) for injection in schedule.injections}
    )
    days = []
    if scheduled_days:
        first, last = scheduled_days[0], scheduled_days[-1]
        days = [
            first + timedelta(days=offset)
            for offset in range((last - first).days + 1)
        ]

    fig, ax = plt.subplots(figsize=(12, 5.6))
    if days:
        loads = [schedule.load.get(day, 0) for day in days]
        colors = [
            "#d97706" if load > max_per_day else "#3b82f6" for load in loads
        ]
        ax.bar(
            days,
            loads,
            width=0.82,
            color=colors,
            edgecolor="white",
            linewidth=0.6,
            label="Уколы за день",
            zorder=2,
        )
        ax.axhline(
            schedule.avg_load,
            color="#d97706",
            linestyle="--",
            linewidth=1.6,
            label=f"Средняя нагрузка: {schedule.avg_load:.2f}",
            zorder=3,
        )
        ax.axhline(
            max_per_day,
            color="#b45309",
            linestyle=":",
            linewidth=1.8,
            label=f"Ориентир нагрузки: {max_per_day}",
            zorder=3,
        )
        interval = max(1, len(days) // 14)
        ax.xaxis.set_major_locator(mdates.DayLocator(interval=interval))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m"))
        for label in ax.get_xticklabels():
            label.set_rotation(45)
            label.set_ha("right")
        top = max(max(loads, default=0), max_per_day, schedule.max_load)
        ax.set_ylim(0, max(1, top) + 1)
        ax.yaxis.set_major_locator(mticker.MaxNLocator(integer=True))
        ax.legend(loc="upper right", frameon=True)
        ax.grid(axis="y", alpha=0.25, zorder=0)
    else:
        ax.text(
            0.5,
            0.5,
            "Нет уколов для отображения",
            ha="center",
            va="center",
            transform=ax.transAxes,
            color="#64748b",
        )
        ax.set_xticks([])
        ax.set_yticks([])

    ax.set_title(
        f"Нагрузка по дням: максимум {schedule.max_load}, "
        f"средняя {schedule.avg_load:.2f}"
    )
    ax.set_xlabel("Дата")
    ax.set_ylabel("Число уколов")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    return _save_figure(fig, filename)


def plot_complexity(
    results: Iterable[dict[str, Any]],
    filename: str = "complexity_chart.png",
) -> Path:
    """Построить два графика по результатам бенчмарка.

    Слева — время работы greedy и exact от числа пациентов (лог-шкала Y).
    Справа — максимальная нагрузка на день у обоих алгоритмов. Точки
    exact со статусом ``timeout`` помечаются на графике.
    """
    points = sorted(
        list(results), key=lambda item: int(item.get("n_patients", 0))
    )
    sizes = [int(item.get("n_patients", 0)) for item in points]
    fig, (ax_time, ax_load) = plt.subplots(1, 2, figsize=(13.5, 5.4))

    if points:
        _plot_time(ax_time, points, sizes)
        _plot_max_load(ax_load, points, sizes)
    else:
        for axis in (ax_time, ax_load):
            axis.text(
                0.5,
                0.5,
                "Нет данных бенчмарка",
                ha="center",
                va="center",
                transform=axis.transAxes,
                color="#64748b",
            )
            axis.set_xticks([])
            axis.set_yticks([])

    ax_time.set_title("Время работы алгоритмов")
    ax_time.set_xlabel("Число пациентов")
    ax_time.set_ylabel("Время, с (логарифмическая шкала)")
    ax_load.set_title("Максимальная нагрузка на день")
    ax_load.set_xlabel("Число пациентов")
    ax_load.set_ylabel("max_load, уколов в день")
    for axis in (ax_time, ax_load):
        axis.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    return _save_figure(fig, filename)


def _plot_time(
    axis: Any, points: list[dict[str, Any]], sizes: list[int]
) -> None:
    """Нарисовать левый график: время работы от размера задачи."""
    greedy_times = [max(float(item.get("greedy_time", 0.0)), 1e-6) for item in points]
    exact_times = [max(float(item.get("exact_time", 0.0)), 1e-6) for item in points]
    axis.semilogy(
        sizes,
        greedy_times,
        marker="o",
        linewidth=2,
        color="#2563eb",
        label="Greedy",
    )
    axis.semilogy(
        sizes,
        exact_times,
        marker="s",
        linewidth=2,
        color="#dc2626",
        label="Exact",
    )
    for item, exact_time in zip(points, exact_times):
        if item.get("exact_status") == "timeout":
            axis.annotate(
                "timeout",
                (int(item.get("n_patients", 0)), exact_time),
                textcoords="offset points",
                xytext=(0, 9),
                ha="center",
                fontsize=8,
                color="#b91c1c",
            )
    axis.set_xticks(sizes)
    axis.grid(True, which="both", alpha=0.25)
    axis.legend(frameon=True)


def _plot_max_load(
    axis: Any, points: list[dict[str, Any]], sizes: list[int]
) -> None:
    """Нарисовать правый график: max_load greedy и exact."""
    greedy_loads = [_optional_float(item.get("greedy_max_load")) for item in points]
    exact_loads = [_optional_float(item.get("exact_max_load")) for item in points]
    axis.plot(
        sizes,
        greedy_loads,
        marker="o",
        linewidth=2,
        color="#2563eb",
        label="Greedy",
    )
    axis.plot(
        sizes,
        exact_loads,
        marker="s",
        linewidth=2,
        linestyle="--",
        color="#dc2626",
        label="Exact",
    )
    for item in points:
        size = int(item.get("n_patients", 0))
        if item.get("exact_max_load") is None:
            axis.annotate(
                "нет решения",
                (size, 0),
                textcoords="offset points",
                xytext=(0, 8),
                ha="center",
                fontsize=8,
                color="#b91c1c",
            )
        elif item.get("exact_status") == "timeout":
            axis.annotate(
                "T",
                (size, float(item["exact_max_load"])),
                textcoords="offset points",
                xytext=(5, 5),
                fontsize=8,
                color="#b91c1c",
            )
    axis.set_xticks(sizes)
    axis.yaxis.set_major_locator(mticker.MaxNLocator(integer=True))
    axis.grid(True, alpha=0.25)
    axis.legend(frameon=True)


def _optional_float(value: Any) -> float:
    """Преобразовать значение в float или вернуть NaN для пропуска."""
    if value is None:
        return float("nan")
    return float(value)
