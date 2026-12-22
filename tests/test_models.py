"""Тесты моделей данных."""

from __future__ import annotations

import json
from datetime import date, datetime

import pytest

from scheduler.models import Injection, Prescription, Schedule


def test_prescription_defaults_and_to_dict() -> None:
    presc = Prescription(
        patient_id="P001",
        patient_name="Иванов И.И.",
        start=date(2026, 3, 1),
        end=date(2026, 3, 10),
        interval_days=2,
    )
    assert presc.tolerance == 0
    assert presc.to_dict() == {
        "patient_id": "P001",
        "patient_name": "Иванов И.И.",
        "start": "2026-03-01",
        "end": "2026-03-10",
        "interval_days": 2,
        "tolerance": 0,
    }


def test_prescription_from_dict_with_tolerance() -> None:
    presc = Prescription.from_dict(
        {
            "patient_id": "P002",
            "patient_name": "Петрова А.С.",
            "start": "2026-03-02",
            "end": "2026-03-12",
            "interval_days": 1,
            "tolerance": 1,
        }
    )
    assert presc.start == date(2026, 3, 2)
    assert presc.end == date(2026, 3, 12)
    assert presc.interval_days == 1
    assert presc.tolerance == 1


@pytest.mark.parametrize(
    "kwargs",
    [
        {"patient_id": "", "patient_name": "Иванов", "start": date(2026, 3, 1), "end": date(2026, 3, 2), "interval_days": 1},
        {"patient_id": "P1", "patient_name": "  ", "start": date(2026, 3, 1), "end": date(2026, 3, 2), "interval_days": 1},
        {"patient_id": "P1", "patient_name": "Иванов", "start": date(2026, 3, 3), "end": date(2026, 3, 2), "interval_days": 1},
        {"patient_id": "P1", "patient_name": "Иванов", "start": date(2026, 3, 1), "end": date(2026, 3, 2), "interval_days": 0},
        {"patient_id": "P1", "patient_name": "Иванов", "start": date(2026, 3, 1), "end": date(2026, 3, 2), "interval_days": 1, "tolerance": -1},
        {"patient_id": "P1", "patient_name": "Иванов", "start": datetime(2026, 3, 1, 9), "end": date(2026, 3, 2), "interval_days": 1},
        {"patient_id": "P1", "patient_name": "Иванов", "start": "2026-03-01", "end": date(2026, 3, 2), "interval_days": 1},
        {"patient_id": "P1", "patient_name": "Иванов", "start": date(2026, 3, 1), "end": date(2026, 3, 2), "interval_days": True},
        {"patient_id": "P1", "patient_name": "Иванов", "start": date(2026, 3, 1), "end": date(2026, 3, 2), "interval_days": 1, "tolerance": 1.5},
    ],
)
def test_prescription_validation(kwargs: dict) -> None:
    with pytest.raises(ValueError):
        Prescription(**kwargs)


@pytest.mark.parametrize(
    "payload, fragment",
    [
        (["not", "object"], "JSON-объектом"),
        ({"patient_name": "Иванов"}, "отсутствуют"),
        ({"patient_id": "P1", "patient_name": "Иванов", "start": "01.03.2026", "end": "2026-03-02", "interval_days": 1}, "YYYY-MM-DD"),
        ({"patient_id": "P1", "patient_name": "Иванов", "start": 20260301, "end": "2026-03-02", "interval_days": 1}, "YYYY-MM-DD"),
    ],
)
def test_prescription_from_dict_errors(payload: object, fragment: str) -> None:
    with pytest.raises(ValueError, match=fragment):
        Prescription.from_dict(payload)  # type: ignore[arg-type]


def test_injection_defaults_and_to_dict() -> None:
    injection = Injection("P001", "Иванов И.И.", date(2026, 3, 2))
    assert injection.scheduled_date is None
    assert injection.tolerance == 0
    assert injection.conflict is False
    data = injection.to_dict()
    assert data["ideal_date"] == "2026-03-02"
    assert data["scheduled_date"] is None

    scheduled = Injection(
        "P001",
        "Иванов И.И.",
        date(2026, 3, 2),
        scheduled_date=date(2026, 3, 3),
        tolerance=1,
        conflict=True,
    )
    assert scheduled.to_dict()["scheduled_date"] == "2026-03-03"
    assert scheduled.to_dict()["tolerance"] == 1
    assert scheduled.to_dict()["conflict"] is True


@pytest.mark.parametrize(
    "kwargs",
    [
        {"patient_id": "", "patient_name": "Иванов", "ideal_date": date(2026, 3, 2)},
        {"patient_id": "P1", "patient_name": "", "ideal_date": date(2026, 3, 2)},
        {"patient_id": "P1", "patient_name": "Иванов", "ideal_date": datetime(2026, 3, 2, 8)},
        {"patient_id": "P1", "patient_name": "Иванов", "ideal_date": date(2026, 3, 2), "scheduled_date": datetime(2026, 3, 3, 8)},
        {"patient_id": "P1", "patient_name": "Иванов", "ideal_date": date(2026, 3, 2), "tolerance": -1},
        {"patient_id": "P1", "patient_name": "Иванов", "ideal_date": date(2026, 3, 2), "tolerance": True},
    ],
)
def test_injection_validation(kwargs: dict) -> None:
    with pytest.raises(ValueError):
        Injection(**kwargs)


def test_schedule_to_dict_is_json_serializable() -> None:
    injections = [
        Injection("P001", "Иванов И.И.", date(2026, 3, 2), date(2026, 3, 2)),
        Injection("P002", "Петрова А.С.", date(2026, 3, 3), date(2026, 3, 2), tolerance=1),
    ]
    schedule = Schedule(
        injections=injections,
        load={date(2026, 3, 3): 1, date(2026, 3, 2): 2},
        max_load=2,
        avg_load=1.5,
        std_load=0.5,
    )
    data = schedule.to_dict()
    assert list(data["load"].keys()) == ["2026-03-02", "2026-03-03"]
    assert data["max_load"] == 2
    assert data["avg_load"] == 1.5
    assert data["std_load"] == 0.5
    assert len(data["injections"]) == 2
    assert data["injections"][1]["scheduled_date"] == "2026-03-02"
    restored = json.loads(json.dumps(data, ensure_ascii=False))
    assert restored == data
