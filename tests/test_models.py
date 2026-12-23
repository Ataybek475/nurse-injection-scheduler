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
        start_date=date(2026, 3, 1),
        interval_days=2,
        injection_count=5,
    )
    assert presc.tolerance == 0
    assert presc.start == date(2026, 3, 1)
    assert presc.calculated_end_date == date(2026, 3, 9)
    assert presc.end == date(2026, 3, 9)
    assert presc.to_dict() == {
        "patient_id": "P001",
        "patient_name": "Иванов И.И.",
        "start_date": "2026-03-01",
        "start": "2026-03-01",
        "end_date": "2026-03-09",
        "end": "2026-03-09",
        "interval_days": 2,
        "injection_count": 5,
        "tolerance": 0,
    }


def test_calculated_end_date_formula() -> None:
    presc = Prescription("P010", "Тестов Т.Т.", date(2026, 3, 3), 2, 5, 1)
    assert presc.calculated_end_date == date(2026, 3, 3) + (date(2026, 3, 11) - date(2026, 3, 3))
    assert (presc.calculated_end_date - presc.start_date).days == 8
    single = Prescription("P011", "Один У.У.", date(2026, 3, 3), 7, 1)
    assert single.calculated_end_date == date(2026, 3, 3)


def test_prescription_from_dict_new_format() -> None:
    presc = Prescription.from_dict(
        {
            "patient_id": "P010",
            "patient_name": "Тестов Т.Т.",
            "start_date": "2026-03-03",
            "interval_days": 2,
            "injection_count": 5,
            "tolerance": 1,
        }
    )
    assert presc.start_date == date(2026, 3, 3)
    assert presc.interval_days == 2
    assert presc.injection_count == 5
    assert presc.tolerance == 1
    assert presc.calculated_end_date == date(2026, 3, 11)


def test_prescription_from_dict_start_alias() -> None:
    presc = Prescription.from_dict(
        {
            "patient_id": "P002",
            "patient_name": "Петрова А.С.",
            "start": "2026-03-02",
            "interval_days": 3,
            "injection_count": 4,
        }
    )
    assert presc.start_date == date(2026, 3, 2)
    assert presc.injection_count == 4
    assert presc.tolerance == 0


def test_prescription_from_dict_legacy_end_computes_count() -> None:
    presc = Prescription.from_dict(
        {
            "patient_id": "P002",
            "patient_name": "Петрова А.С.",
            "start": "2026-03-03",
            "end": "2026-03-15",
            "interval_days": 2,
            "tolerance": 1,
        }
    )
    assert presc.start_date == date(2026, 3, 3)
    assert presc.injection_count == 7
    assert presc.tolerance == 1
    assert presc.calculated_end_date == date(2026, 3, 15)


def test_prescription_from_dict_legacy_end_off_grid() -> None:
    presc = Prescription.from_dict(
        {
            "patient_id": "P003",
            "patient_name": "Смирнов Д.В.",
            "start": "2026-03-01",
            "end": "2026-03-06",
            "interval_days": 2,
        }
    )
    assert presc.injection_count == 3
    assert presc.calculated_end_date == date(2026, 3, 5)


def test_prescription_from_dict_injection_count_wins_over_end() -> None:
    presc = Prescription.from_dict(
        {
            "patient_id": "P004",
            "patient_name": "Кузнецова Е.А.",
            "start": "2026-03-03",
            "end": "2026-03-20",
            "interval_days": 2,
            "injection_count": 5,
        }
    )
    assert presc.injection_count == 5
    assert presc.calculated_end_date == date(2026, 3, 11)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"patient_id": "", "patient_name": "Иванов", "start_date": date(2026, 3, 1), "interval_days": 1, "injection_count": 1},
        {"patient_id": "P1", "patient_name": "  ", "start_date": date(2026, 3, 1), "interval_days": 1, "injection_count": 1},
        {"patient_id": "P1", "patient_name": "Иванов", "start_date": "2026-03-01", "interval_days": 1, "injection_count": 1},
        {"patient_id": "P1", "patient_name": "Иванов", "start_date": datetime(2026, 3, 1, 9), "interval_days": 1, "injection_count": 1},
        {"patient_id": "P1", "patient_name": "Иванов", "start_date": date(2026, 3, 1), "interval_days": 0, "injection_count": 1},
        {"patient_id": "P1", "patient_name": "Иванов", "start_date": date(2026, 3, 1), "interval_days": True, "injection_count": 1},
        {"patient_id": "P1", "patient_name": "Иванов", "start_date": date(2026, 3, 1), "interval_days": 1, "injection_count": 0},
        {"patient_id": "P1", "patient_name": "Иванов", "start_date": date(2026, 3, 1), "interval_days": 1, "injection_count": -2},
        {"patient_id": "P1", "patient_name": "Иванов", "start_date": date(2026, 3, 1), "interval_days": 1, "injection_count": True},
        {"patient_id": "P1", "patient_name": "Иванов", "start_date": date(2026, 3, 1), "interval_days": 1, "injection_count": 1, "tolerance": -1},
        {"patient_id": "P1", "patient_name": "Иванов", "start_date": date(2026, 3, 1), "interval_days": 1, "injection_count": 1, "tolerance": 1.5},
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
        ({"patient_id": "P1", "patient_name": "Иванов", "start_date": "2026-03-01", "interval_days": 1}, "injection_count"),
        ({"patient_id": "P1", "patient_name": "Иванов", "start_date": "01.03.2026", "interval_days": 1, "injection_count": 1}, "YYYY-MM-DD"),
        ({"patient_id": "P1", "patient_name": "Иванов", "start_date": 20260301, "interval_days": 1, "injection_count": 1}, "YYYY-MM-DD"),
        ({"patient_id": "P1", "patient_name": "Иванов", "start": "2026-03-01", "end": "01.03.2026", "interval_days": 1}, "YYYY-MM-DD"),
        ({"patient_id": "P1", "patient_name": "Иванов", "start": "2026-03-05", "end": "2026-03-01", "interval_days": 1}, "injection_count"),
        ({"patient_id": "P1", "patient_name": "Иванов", "start": "2026-03-01", "end": "2026-03-05", "interval_days": 0}, "interval_days"),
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
