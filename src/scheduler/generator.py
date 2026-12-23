"""Генерация уколов из назначений врача."""

from __future__ import annotations

from datetime import timedelta
from typing import Iterable

from .models import Injection, Prescription


def effective_tolerance(presc: Prescription) -> int:
    """Допуск с учётом запрета двух уколов одного пациента в один день.

    При интервале 1 день соседние уколы идут подряд, поэтому сдвиг сделал
    бы возможным попадание двух уколов пациента в один день. Для такого
    курса допуск фактически равен 0.
    """
    if presc.interval_days == 1:
        return 0
    return presc.tolerance


def generate_injections(presc: Prescription) -> list[Injection]:
    """Построить уколы одного курса ровно ``injection_count`` раз.

    Идеальные даты идут от ``start_date`` с шагом ``interval_days``.
    Последняя идеальная дата равна
    ``start_date + (injection_count - 1) * interval_days``.
    """
    tolerance = effective_tolerance(presc)
    injections: list[Injection] = []
    for index in range(presc.injection_count):
        ideal = presc.start_date + timedelta(days=index * presc.interval_days)
        injections.append(
            Injection(
                patient_id=presc.patient_id,
                patient_name=presc.patient_name,
                ideal_date=ideal,
                tolerance=tolerance,
            )
        )
    return injections


def generate_all(prescriptions: Iterable[Prescription]) -> list[Injection]:
    """Объединить уколы всех назначений, сохраняя порядок пациентов."""
    result: list[Injection] = []
    for presc in prescriptions:
        result.extend(generate_injections(presc))
    return result
