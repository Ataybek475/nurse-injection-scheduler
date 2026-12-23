"""Модели данных для планировщика уколов.

Все даты хранятся как :class:`datetime.date` без времени. В JSON даты
записываются строками в формате ``YYYY-MM-DD``.

Назначение врача задаётся датой первого укола, интервалом, количеством
уколов и допуском. Дата окончания курса вычисляется автоматически:
``start_date + (injection_count - 1) * interval_days``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Mapping


def _check_plain_date(value: Any, field_name: str) -> None:
    """Проверить, что значение является датой без времени."""
    if isinstance(value, datetime) or not isinstance(value, date):
        raise ValueError(
            f"Поле '{field_name}' должно быть датой datetime.date (без времени)"
        )


def _check_non_empty_str(value: Any, field_name: str) -> None:
    """Проверить, что значение является непустой строкой."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Поле '{field_name}' должно быть непустой строкой")


def _check_int(value: Any, field_name: str, minimum: int) -> None:
    """Проверить, что значение является целым числом не меньше ``minimum``."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Поле '{field_name}' должно быть целым числом")
    if value < minimum:
        raise ValueError(
            f"Поле '{field_name}' должно быть >= {minimum}, получено {value}"
        )


def _parse_iso_date(value: Any, field_name: str) -> date:
    """Разобрать дату из строки JSON в формате ``YYYY-MM-DD``."""
    if not isinstance(value, str):
        raise ValueError(
            f"Поле '{field_name}' должно быть строкой в формате YYYY-MM-DD"
        )
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(
            f"Поле '{field_name}' должно быть датой в формате YYYY-MM-DD, "
            f"получено {value!r}"
        ) from exc


@dataclass
class Prescription:
    """Назначение курса уколов одному пациенту.

    Attributes:
        patient_id: Уникальный идентификатор пациента.
        patient_name: ФИО пациента для календаря.
        start_date: Дата первого укола по плану.
        interval_days: Интервал между уколами в днях (>= 1).
        injection_count: Сколько всего уколов нужно сделать (>= 1).
        tolerance: На сколько дней можно сдвигать каждый укол в обе стороны.
    """

    patient_id: str
    patient_name: str
    start_date: date
    interval_days: int
    injection_count: int
    tolerance: int = 0

    def __post_init__(self) -> None:
        _check_non_empty_str(self.patient_id, "patient_id")
        _check_non_empty_str(self.patient_name, "patient_name")
        _check_plain_date(self.start_date, "start_date")
        _check_int(self.interval_days, "interval_days", minimum=1)
        _check_int(self.injection_count, "injection_count", minimum=1)
        _check_int(self.tolerance, "tolerance", minimum=0)

    @property
    def start(self) -> date:
        """Старый псевдоним для ``start_date`` (обратная совместимость)."""
        return self.start_date

    @property
    def calculated_end_date(self) -> date:
        """Расчётная дата последнего укола по плану."""
        return self.start_date + timedelta(
            days=(self.injection_count - 1) * self.interval_days
        )

    @property
    def end(self) -> date:
        """Старый псевдоним для ``calculated_end_date``."""
        return self.calculated_end_date

    def to_dict(self) -> dict[str, Any]:
        """Сериализовать назначение в JSON-совместимый словарь."""
        end = self.calculated_end_date.isoformat()
        start = self.start_date.isoformat()
        return {
            "patient_id": self.patient_id,
            "patient_name": self.patient_name,
            "start_date": start,
            "start": start,
            "end_date": end,
            "end": end,
            "interval_days": self.interval_days,
            "injection_count": self.injection_count,
            "tolerance": self.tolerance,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Prescription":
        """Создать назначение из словаря, полученного из JSON.

        Поддерживаются оба формата:

        * новый: ``start_date`` (или ``start``), ``interval_days``,
          ``injection_count``, ``tolerance``;
        * старый: ``start``, ``end``, ``interval_days`` — количество уколов
          вычисляется как ``((end - start).days // interval_days) + 1``.

        Raises:
            ValueError: Если словарь имеет неверную структуру или значения.
        """
        if not isinstance(data, Mapping):
            raise ValueError("Назначение должно быть JSON-объектом")
        missing: list[str] = []
        for key in ("patient_id", "patient_name"):
            if key not in data:
                missing.append(key)
        if "start_date" not in data and "start" not in data:
            missing.append("start_date")
        if "interval_days" not in data:
            missing.append("interval_days")
        if (
            "injection_count" not in data
            and "end" not in data
            and "end_date" not in data
        ):
            missing.append("injection_count")
        if missing:
            raise ValueError(
                "В назначении отсутствуют обязательные поля: "
                + ", ".join(missing)
            )

        start_raw = data["start_date"] if "start_date" in data else data["start"]
        start_date = _parse_iso_date(start_raw, "start_date")
        interval_days = data["interval_days"]

        if "injection_count" in data:
            injection_count = data["injection_count"]
        else:
            end_raw = data["end"] if "end" in data else data["end_date"]
            end_date = _parse_iso_date(end_raw, "end")
            _check_int(interval_days, "interval_days", minimum=1)
            injection_count = ((end_date - start_date).days // interval_days) + 1

        return cls(
            patient_id=data["patient_id"],
            patient_name=data["patient_name"],
            start_date=start_date,
            interval_days=interval_days,
            injection_count=injection_count,
            tolerance=data.get("tolerance", 0),
        )


@dataclass
class Injection:
    """Один укол: идеальная дата и фактическая дата в расписании.

    Attributes:
        patient_id: Идентификатор пациента.
        patient_name: ФИО пациента.
        ideal_date: Дата укола по назначению врача.
        scheduled_date: Дата после балансировки; ``None`` до планирования.
        tolerance: Допустимый сдвиг в днях (переносится из назначения).
        conflict: Оставлено для обратной совместимости; жёсткого лимита
            больше нет, поэтому алгоритмы всегда ставят ``False``.
    """

    patient_id: str
    patient_name: str
    ideal_date: date
    scheduled_date: date | None = None
    tolerance: int = 0
    conflict: bool = False

    def __post_init__(self) -> None:
        _check_non_empty_str(self.patient_id, "patient_id")
        _check_non_empty_str(self.patient_name, "patient_name")
        _check_plain_date(self.ideal_date, "ideal_date")
        if self.scheduled_date is not None:
            _check_plain_date(self.scheduled_date, "scheduled_date")
        _check_int(self.tolerance, "tolerance", minimum=0)

    def to_dict(self) -> dict[str, Any]:
        """Сериализовать укол в JSON-совместимый словарь."""
        return {
            "patient_id": self.patient_id,
            "patient_name": self.patient_name,
            "ideal_date": self.ideal_date.isoformat(),
            "scheduled_date": (
                self.scheduled_date.isoformat()
                if self.scheduled_date is not None
                else None
            ),
            "tolerance": self.tolerance,
            "conflict": self.conflict,
        }


@dataclass
class Schedule:
    """Готовое расписание уколов и его метрики нагрузки.

    Attributes:
        injections: Уколы с заполненными ``scheduled_date``.
        load: Число уколов по датам (только дни с ненулевой нагрузкой).
        max_load: Максимальная нагрузка за день.
        avg_load: Средняя нагрузка по дням, в которые есть уколы.
        std_load: Среднеквадратичное отклонение нагрузки по этим дням.
    """

    injections: list[Injection]
    load: dict[date, int]
    max_load: int
    avg_load: float
    std_load: float

    def to_dict(self) -> dict[str, Any]:
        """Сериализовать расписание в JSON-совместимый словарь."""
        return {
            "injections": [injection.to_dict() for injection in self.injections],
            "load": {
                day.isoformat(): self.load[day] for day in sorted(self.load)
            },
            "max_load": self.max_load,
            "avg_load": self.avg_load,
            "std_load": self.std_load,
        }
