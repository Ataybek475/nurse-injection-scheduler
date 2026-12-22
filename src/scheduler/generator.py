"""Генерация уколов из назначений врача."""

from __future__ import annotations

from datetime import timedelta
from typing import Iterable

from .models import Injection, Prescription


def generate_injections(presc: Prescription) -> list[Injection]:
    """Построить все уколы одного курса с шагом ``interval_days``.

    Уколы создаются на датах ``start, start + interval, ...`` до тех пор,
    пока дата не превысит ``end``. Поэтому при ``start == end`` или при
    интервале больше длины курса получается ровно один укол.
    """
    injections: list[Injection] = []
    current = presc.start
    while current <= presc.end:
        injections.append(
            Injection(
                patient_id=presc.patient_id,
                patient_name=presc.patient_name,
                ideal_date=current,
                tolerance=presc.tolerance,
            )
        )
        current += timedelta(days=presc.interval_days)
    return injections


def generate_all(prescriptions: Iterable[Prescription]) -> list[Injection]:
    """Объединить уколы всех назначений, сохраняя порядок пациентов."""
    result: list[Injection] = []
    for presc in prescriptions:
        result.extend(generate_injections(presc))
    return result
