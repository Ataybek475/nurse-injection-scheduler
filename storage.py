"""SQLite-хранилище интерактивного веб-приложения nurse-injection-scheduler.

Файл базы по умолчанию — ``data/app.db`` (папка исключена из Git).
Таблицы:

* ``prescriptions`` — назначения врача: ``start_date``, ``interval_days``,
  ``injection_count``, ``tolerance``, статус (активные и отменённые);
* ``injection_status`` — уколы, их даты и статусы (pending/done/cancelled);
* ``settings`` — ориентир высокой нагрузки ``max_per_day`` и ``needs_rebuild``.

Дата окончания курса не хранится: она вычисляется как
``start_date + (injection_count - 1) * interval_days``. Если существующая
база создана по старой схеме (с обязательным ``end_date``), при открытии
таблицы автоматически пересоздаются и демо-данные загружаются заново.

Жёсткого лимита уколов в день нет: ``max_per_day`` — только ориентир для
подсветки высокой нагрузки. Уже отмеченные ``done`` уколы фиксируются на
своей дате и учитываются как занятая нагрузка.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from scheduler.generator import generate_injections
from scheduler.greedy import greedy_schedule
from scheduler.metrics import compute_metrics
from scheduler.models import Injection, Prescription

ROOT = Path(__file__).resolve().parent
DEMO_JSON = ROOT / "examples" / "demo_data.json"

DEFAULT_MAX_PER_DAY = 8
INJECTION_STATUSES = ("pending", "done", "cancelled")
WEEKDAY_NAMES = (
    "Понедельник",
    "Вторник",
    "Среда",
    "Четверг",
    "Пятница",
    "Суббота",
    "Воскресенье",
)

REQUIRED_PRESCRIPTION_COLUMNS = {
    "id",
    "patient_id",
    "patient_name",
    "start_date",
    "interval_days",
    "injection_count",
    "tolerance",
    "status",
}

logger = logging.getLogger("scheduler.web")

SCHEMA = """
CREATE TABLE IF NOT EXISTS prescriptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id TEXT NOT NULL,
    patient_name TEXT NOT NULL,
    start_date TEXT NOT NULL,
    interval_days INTEGER NOT NULL,
    injection_count INTEGER NOT NULL,
    tolerance INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active'
);

CREATE TABLE IF NOT EXISTS injection_status (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prescription_id INTEGER NOT NULL,
    patient_id TEXT NOT NULL,
    ideal_date TEXT NOT NULL,
    scheduled_date TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    completed_at TEXT,
    FOREIGN KEY (prescription_id) REFERENCES prescriptions (id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_injection_prescription_ideal
    ON injection_status (prescription_id, ideal_date);

CREATE INDEX IF NOT EXISTS idx_injection_prescription
    ON injection_status (prescription_id);

CREATE INDEX IF NOT EXISTS idx_injection_scheduled
    ON injection_status (scheduled_date);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Открыть соединение с SQLite и создать папку для файла базы."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _prescription_schema_compatible(conn: sqlite3.Connection) -> bool:
    """Проверить, что таблица prescriptions соответствует новой схеме."""
    columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(prescriptions)").fetchall()
    }
    return (
        REQUIRED_PRESCRIPTION_COLUMNS <= columns
        and "end_date" not in columns
    )


def _reset_database(conn: sqlite3.Connection) -> None:
    """Удалить несовместимые таблицы и создать новую схему."""
    conn.executescript(
        "DROP TABLE IF EXISTS injection_status;\n"
        "DROP TABLE IF EXISTS prescriptions;\n"
        "DROP TABLE IF EXISTS settings;\n"
    )
    conn.executescript(SCHEMA)
    logger.warning(
        "Обнаружена несовместимая схема SQLite: таблицы пересозданы, "
        "демо-данные загружаются заново"
    )


def open_db(db_path: str | Path) -> sqlite3.Connection:
    """Открыть базу, проверить схему и загрузить демо-данные, если она пуста."""
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        if not _prescription_schema_compatible(conn):
            _reset_database(conn)
        count = conn.execute("SELECT COUNT(*) FROM prescriptions").fetchone()[0]
        if count == 0:
            _seed_demo(conn)
        conn.commit()
    except Exception:
        conn.close()
        raise
    return conn


def _now_iso() -> str:
    """Текущее время в UTC в формате ISO 8601."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _seed_demo(conn: sqlite3.Connection, demo_path: str | Path = DEMO_JSON) -> None:
    """Загрузить демо-назначения из examples/demo_data.json и построить график."""
    source = Path(demo_path)
    data = json.loads(source.read_text(encoding="utf-8"))
    raw_settings = data.get("settings") or {}
    max_per_day = raw_settings.get("max_per_day", DEFAULT_MAX_PER_DAY)
    if (
        isinstance(max_per_day, bool)
        or not isinstance(max_per_day, int)
        or max_per_day < 1
    ):
        max_per_day = DEFAULT_MAX_PER_DAY

    prescriptions = [
        Prescription.from_dict(item) for item in data.get("prescriptions", [])
    ]

    pairs: list[tuple[int, Injection]] = []
    for presc in prescriptions:
        prescription_id = _insert_prescription_row(conn, presc)
        for injection in generate_injections(presc):
            pairs.append((prescription_id, injection))

    pairs.sort(key=lambda pair: pair[1].ideal_date)
    plain = [injection for _, injection in pairs]
    schedule = greedy_schedule(plain, max_per_day)
    for (prescription_id, injection), scheduled in zip(pairs, schedule.injections):
        day = scheduled.scheduled_date or injection.ideal_date
        conn.execute(
            "INSERT INTO injection_status "
            "(prescription_id, patient_id, ideal_date, scheduled_date, status, completed_at) "
            "VALUES (?, ?, ?, ?, 'pending', NULL)",
            (
                prescription_id,
                injection.patient_id,
                injection.ideal_date.isoformat(),
                day.isoformat(),
            ),
        )

    set_setting(conn, "max_per_day", str(max_per_day))
    set_setting(conn, "needs_rebuild", "0")
    conn.commit()
    logger.info(
        "Демо-данные загружены в БД: назначений %s, уколов %s",
        len(prescriptions),
        len(pairs),
    )


def _insert_prescription_row(conn: sqlite3.Connection, presc: Prescription) -> int:
    """Вставить строку назначения и вернуть её id."""
    cursor = conn.execute(
        "INSERT INTO prescriptions "
        "(patient_id, patient_name, start_date, interval_days, "
        "injection_count, tolerance, status) "
        "VALUES (?, ?, ?, ?, ?, ?, 'active')",
        (
            presc.patient_id,
            presc.patient_name,
            presc.start_date.isoformat(),
            presc.interval_days,
            presc.injection_count,
            presc.tolerance,
        ),
    )
    return int(cursor.lastrowid)


def _prescription_dict(row: sqlite3.Row) -> dict[str, Any]:
    """Преобразовать строку назначения в JSON-совместимый словарь."""
    start = date.fromisoformat(row["start_date"])
    interval_days = int(row["interval_days"])
    injection_count = int(row["injection_count"])
    end = start + timedelta(days=(injection_count - 1) * interval_days)
    start_iso = start.isoformat()
    end_iso = end.isoformat()
    return {
        "id": row["id"],
        "patient_id": row["patient_id"],
        "patient_name": row["patient_name"],
        "start": start_iso,
        "end": end_iso,
        "start_date": start_iso,
        "end_date": end_iso,
        "calculated_end_date": end_iso,
        "interval_days": interval_days,
        "injection_count": injection_count,
        "tolerance": row["tolerance"],
        "status": row["status"],
    }


_INJECTION_SELECT = (
    "SELECT i.*, p.patient_name AS patient_name, "
    "p.status AS prescription_status, p.tolerance AS tolerance, "
    "p.interval_days AS interval_days, "
    "p.injection_count AS injection_count, "
    "p.start_date AS prescription_start_date "
    "FROM injection_status i "
    "JOIN prescriptions p ON p.id = i.prescription_id "
)


def _injection_row(conn: sqlite3.Connection, injection_id: int) -> sqlite3.Row | None:
    """Получить строку укола вместе с данными его назначения."""
    return conn.execute(
        _INJECTION_SELECT + "WHERE i.id = ?",
        (injection_id,),
    ).fetchone()


def _injection_dict(row: sqlite3.Row) -> dict[str, Any]:
    """Преобразовать строку укола в JSON-совместимый словарь."""
    day = row["scheduled_date"] or row["ideal_date"]
    return {
        "id": row["id"],
        "prescription_id": row["prescription_id"],
        "patient_id": row["patient_id"],
        "patient_name": row["patient_name"],
        "ideal_date": row["ideal_date"],
        "scheduled_date": day,
        "status": row["status"],
        "completed_at": row["completed_at"],
        "prescription_status": row["prescription_status"],
        "interval_days": row["interval_days"],
        "injection_count": row["injection_count"],
        "tolerance": row["tolerance"],
        "conflict": False,
    }


def get_setting(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    """Прочитать значение настройки из таблицы settings."""
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row is not None else default


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    """Записать значение настройки (без commit — его делает вызывающий код)."""
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value)),
    )


def get_max_per_day(conn: sqlite3.Connection) -> int:
    """Вернуть ориентир высокой нагрузки в день (не ограничение)."""
    raw = get_setting(conn, "max_per_day")
    try:
        value = int(raw) if raw is not None else DEFAULT_MAX_PER_DAY
    except (TypeError, ValueError):
        return DEFAULT_MAX_PER_DAY
    return value if value >= 1 else DEFAULT_MAX_PER_DAY


def get_settings(conn: sqlite3.Connection) -> dict[str, Any]:
    """Настройки интерфейса для GET /api/settings."""
    return {
        "max_per_day": get_max_per_day(conn),
        "needs_rebuild": get_setting(conn, "needs_rebuild", "0") == "1",
    }


def set_max_per_day(conn: sqlite3.Connection, value: Any) -> dict[str, Any]:
    """Сохранить ориентир высокой нагрузки (на расписание не влияет)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("max_per_day должен быть целым числом")
    if value < 1:
        raise ValueError("max_per_day должен быть >= 1")
    set_setting(conn, "max_per_day", str(value))
    conn.commit()
    return get_settings(conn)


def list_prescriptions(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Все назначения в порядке добавления (по возрастанию id)."""
    rows = conn.execute("SELECT * FROM prescriptions ORDER BY id").fetchall()
    return [_prescription_dict(row) for row in rows]


def add_prescription(conn: sqlite3.Connection, presc: Prescription) -> dict[str, Any]:
    """Добавить назначение, создать уколы и сразу пересчитать расписание greedy."""
    prescription_id = _insert_prescription_row(conn, presc)
    for injection in generate_injections(presc):
        ideal = injection.ideal_date.isoformat()
        conn.execute(
            "INSERT INTO injection_status "
            "(prescription_id, patient_id, ideal_date, scheduled_date, status, completed_at) "
            "VALUES (?, ?, ?, ?, 'pending', NULL)",
            (prescription_id, presc.patient_id, ideal, ideal),
        )
    set_setting(conn, "needs_rebuild", "1")
    conn.commit()
    # Новое назначение сразу распределяется по дням без ручного пересчёта.
    rebuild_schedule(conn, algorithm="greedy")
    row = conn.execute(
        "SELECT * FROM prescriptions WHERE id = ?", (prescription_id,)
    ).fetchone()
    return _prescription_dict(row)


def cancel_prescription(conn: sqlite3.Connection, prescription_id: int) -> dict[str, Any] | None:
    """Отменить назначение: статус cancelled, невыполненные уколы удаляются."""
    row = conn.execute(
        "SELECT * FROM prescriptions WHERE id = ?", (prescription_id,)
    ).fetchone()
    if row is None:
        return None
    if row["status"] != "cancelled":
        conn.execute(
            "UPDATE prescriptions SET status = 'cancelled' WHERE id = ?",
            (prescription_id,),
        )
        # Выполненные уколы остаются в истории, остальные строки убираем.
        conn.execute(
            "DELETE FROM injection_status WHERE prescription_id = ? AND status != 'done'",
            (prescription_id,),
        )
        set_setting(conn, "needs_rebuild", "1")
        conn.commit()
    updated = conn.execute(
        "SELECT * FROM prescriptions WHERE id = ?", (prescription_id,)
    ).fetchone()
    return _prescription_dict(updated)


def update_injection_status(
    conn: sqlite3.Connection, injection_id: int, status: str
) -> dict[str, Any] | None:
    """Изменить статус укола: done, pending или cancelled."""
    if status not in INJECTION_STATUSES:
        raise ValueError(
            "Недопустимый статус: ожидается done, pending или cancelled"
        )
    row = _injection_row(conn, injection_id)
    if row is None:
        return None
    if row["prescription_status"] == "cancelled":
        raise ValueError("Нельзя изменить укол отменённого назначения")

    if status == "done":
        completed_at = row["completed_at"] or _now_iso()
        scheduled = row["scheduled_date"] or row["ideal_date"]
        conn.execute(
            "UPDATE injection_status SET status = 'done', scheduled_date = ?, "
            "completed_at = ? WHERE id = ?",
            (scheduled, completed_at, injection_id),
        )
    elif status == "pending":
        conn.execute(
            "UPDATE injection_status SET status = 'pending', completed_at = NULL "
            "WHERE id = ?",
            (injection_id,),
        )
    else:
        conn.execute(
            "UPDATE injection_status SET status = 'cancelled', completed_at = NULL "
            "WHERE id = ?",
            (injection_id,),
        )
    conn.commit()

    updated = _injection_row(conn, injection_id)
    return {
        "id": updated["id"],
        "prescription_id": updated["prescription_id"],
        "patient_id": updated["patient_id"],
        "patient_name": updated["patient_name"],
        "ideal_date": updated["ideal_date"],
        "scheduled_date": updated["scheduled_date"] or updated["ideal_date"],
        "status": updated["status"],
        "completed_at": updated["completed_at"],
        "prescription_status": updated["prescription_status"],
        "interval_days": updated["interval_days"],
        "injection_count": updated["injection_count"],
        "tolerance": updated["tolerance"],
    }


def get_today_payload(
    conn: sqlite3.Connection, on_date: date | None = None
) -> dict[str, Any]:
    """Список уколов на указанную дату (по умолчанию — на сегодня).

    Возвращает ``{date, weekday_name, total, done, pending, items}``.
    Отменённые уколы не попадают в список; выполненные и ожидающие —
    попадают. Дата берётся по локальному времени сервера.
    """
    day = on_date or date.today()
    iso = day.isoformat()
    rows = conn.execute(
        _INJECTION_SELECT
        + "WHERE COALESCE(i.scheduled_date, i.ideal_date) = ? "
        "AND i.status != 'cancelled' "
        "ORDER BY i.id",
        (iso,),
    ).fetchall()
    items = [_injection_dict(row) for row in rows]
    done = sum(1 for item in items if item["status"] == "done")
    pending = sum(1 for item in items if item["status"] == "pending")
    return {
        "date": iso,
        "weekday_name": WEEKDAY_NAMES[day.weekday()],
        "total": len(items),
        "done": done,
        "pending": pending,
        "items": items,
    }


def _pending_dates_from_schedule(
    pending: list[Injection], scheduled_injections: list[Injection]
) -> list[date]:
    """Сопоставить даты результата алгоритма исходным уколам ``pending``."""
    buckets: dict[tuple[str, date, int], list[int]] = defaultdict(list)
    for index, injection in enumerate(pending):
        key = (injection.patient_id, injection.ideal_date, injection.tolerance)
        buckets[key].append(index)
    dates: list[date | None] = [None] * len(pending)
    for result in scheduled_injections:
        key = (result.patient_id, result.ideal_date, result.tolerance)
        bucket = buckets.get(key)
        if bucket:
            index = bucket.pop(0)
            dates[index] = result.scheduled_date or result.ideal_date
    return [
        day if day is not None else pending[index].ideal_date
        for index, day in enumerate(dates)
    ]


def _greedy_dates(
    pending: list[Injection],
    fixed_items: list[dict[str, Any]],
    max_per_day: int,
) -> list[date]:
    """Жадный алгоритм с зафиксированными done-уколами.

    Выполненные уколы остаются на своей дате, занимают место в дне и
    запрещают повторный укол тому же пациенту в этот день.
    """
    fixed_injections = [
        Injection(
            patient_id=item["patient_id"],
            patient_name=item["patient_name"],
            ideal_date=item["date"],
            scheduled_date=item["date"],
            tolerance=0,
        )
        for item in fixed_items
    ]
    schedule = greedy_schedule(pending, max_per_day, fixed=fixed_injections)
    return _pending_dates_from_schedule(pending, schedule.injections)


def _exact_dates(
    pending: list[Injection],
    fixed_items: list[dict[str, Any]],
    max_per_day: int,
    time_limit_sec: float,
) -> list[date] | None:
    """Точный алгоритм с зафиксированными done-уколами.

    Выполненные уколы передаются в ``exact_schedule`` как задачи с
    ``tolerance = 0`` и датой, равной фактической дате выполнения: так они
    занимают место в дне и не могут быть перенесены. Возвращает даты для
    ``pending`` или ``None`` при сбое поиска.
    """
    from scheduler.exact import exact_schedule

    combined: list[Injection] = [
        Injection(
            patient_id=item["patient_id"],
            patient_name=item["patient_name"],
            ideal_date=item["date"],
            scheduled_date=item["date"],
            tolerance=0,
        )
        for item in fixed_items
    ]
    combined.extend(pending)

    schedule = exact_schedule(
        combined, max_per_day=max_per_day, time_limit_sec=time_limit_sec
    )
    if schedule is None:
        return None
    return _pending_dates_from_schedule(pending, schedule.injections)


def rebuild_schedule(
    conn: sqlite3.Connection,
    algorithm: str = "greedy",
    max_per_day: Any = None,
    time_limit_sec: float = 5.0,
) -> dict[str, Any]:
    """Пересчитать расписание по всем активным назначениям.

    ``max_per_day`` — необязательный ориентир для подсветки высокой
    нагрузки, а не запрет: алгоритм всегда ставит все уколы.
    """
    if not isinstance(algorithm, str) or algorithm.lower() not in ("greedy", "exact"):
        raise ValueError("algorithm должен быть 'greedy' или 'exact'")
    algorithm = algorithm.lower()
    if (
        isinstance(time_limit_sec, bool)
        or not isinstance(time_limit_sec, (int, float))
        or time_limit_sec < 0
    ):
        raise ValueError("time_limit должен быть числом >= 0")
    if max_per_day is not None:
        set_max_per_day(conn, max_per_day)
    limit = get_max_per_day(conn)

    active_rows = conn.execute(
        "SELECT * FROM prescriptions WHERE status = 'active' ORDER BY id"
    ).fetchall()

    done_rows = conn.execute(
        "SELECT i.*, p.patient_name AS patient_name "
        "FROM injection_status i JOIN prescriptions p ON p.id = i.prescription_id "
        "WHERE i.status = 'done' ORDER BY i.id"
    ).fetchall()
    fixed_items: list[dict[str, Any]] = []
    for row in done_rows:
        day_iso = row["scheduled_date"] or row["ideal_date"]
        if not day_iso:
            continue
        day = date.fromisoformat(day_iso)
        fixed_items.append(
            {
                "patient_id": row["patient_id"],
                "patient_name": row["patient_name"],
                "date": day,
            }
        )

    pending_entries: list[dict[str, Any]] = []
    for presc_row in active_rows:
        presc = Prescription(
            patient_id=presc_row["patient_id"],
            patient_name=presc_row["patient_name"],
            start_date=date.fromisoformat(presc_row["start_date"]),
            interval_days=presc_row["interval_days"],
            injection_count=presc_row["injection_count"],
            tolerance=presc_row["tolerance"],
        )
        ideal_dates = [injection.ideal_date for injection in generate_injections(presc)]
        tolerance_by_ideal = {
            injection.ideal_date.isoformat(): injection.tolerance
            for injection in generate_injections(presc)
        }
        ideal_set = {day.isoformat() for day in ideal_dates}

        existing = conn.execute(
            "SELECT * FROM injection_status WHERE prescription_id = ?",
            (presc_row["id"],),
        ).fetchall()
        pending_rows: dict[str, sqlite3.Row] = {}
        cancelled_ideals: set[str] = set()
        done_ideals: set[str] = set()
        for row in existing:
            iso = row["ideal_date"]
            if row["status"] == "done":
                done_ideals.add(iso)
                continue  # уже учтён в fixed_load
            if iso not in ideal_set:
                conn.execute("DELETE FROM injection_status WHERE id = ?", (row["id"],))
                continue
            if row["status"] == "pending":
                pending_rows[iso] = row
            elif row["status"] == "cancelled":
                cancelled_ideals.add(iso)

        for ideal in ideal_dates:
            iso = ideal.isoformat()
            if iso in cancelled_ideals or iso in done_ideals:
                continue
            existing_row = pending_rows.get(iso)
            pending_entries.append(
                {
                    "row_id": existing_row["id"] if existing_row is not None else None,
                    "prescription_id": presc_row["id"],
                    "patient_id": presc.patient_id,
                    "patient_name": presc.patient_name,
                    "ideal_date": ideal,
                    "tolerance": tolerance_by_ideal[iso],
                }
            )

    pending_injections = [
        Injection(
            patient_id=entry["patient_id"],
            patient_name=entry["patient_name"],
            ideal_date=entry["ideal_date"],
            tolerance=entry["tolerance"],
        )
        for entry in pending_entries
    ]

    dates: list[date] = []
    if pending_injections:
        dates = _greedy_dates(pending_injections, fixed_items, limit)
        if algorithm == "exact":
            exact_result = _exact_dates(
                pending_injections, fixed_items, limit, float(time_limit_sec)
            )
            if exact_result is None:
                logger.warning(
                    "Точный алгоритм не вернул расписание, используется greedy"
                )
            else:
                dates = exact_result

    for entry, day in zip(pending_entries, dates):
        iso = day.isoformat()
        if entry["row_id"] is None:
            conn.execute(
                "INSERT INTO injection_status "
                "(prescription_id, patient_id, ideal_date, scheduled_date, status, completed_at) "
                "VALUES (?, ?, ?, ?, 'pending', NULL)",
                (
                    entry["prescription_id"],
                    entry["patient_id"],
                    entry["ideal_date"].isoformat(),
                    iso,
                ),
            )
        else:
            conn.execute(
                "UPDATE injection_status SET scheduled_date = ?, status = 'pending', "
                "completed_at = NULL WHERE id = ?",
                (iso, entry["row_id"]),
            )

    set_setting(conn, "needs_rebuild", "0")
    conn.commit()
    payload = schedule_payload(conn)
    payload["algorithm"] = algorithm
    return payload


def schedule_payload(
    conn: sqlite3.Connection, on_date: date | None = None
) -> dict[str, Any]:
    """Собрать расписание, метрики и календарь по дням для GET /api/schedule.

    Если передан ``on_date``, поля ``days`` и ``injections`` фильтруются на
    этот день, а в ответ добавляется сводка ``on_date`` (как в /api/today).
    """
    rows = conn.execute(
        _INJECTION_SELECT
        + "ORDER BY COALESCE(i.scheduled_date, i.ideal_date), i.id"
    ).fetchall()
    limit = get_max_per_day(conn)

    load: dict[str, int] = defaultdict(int)
    for row in rows:
        if row["status"] == "cancelled":
            continue
        day = row["scheduled_date"] or row["ideal_date"]
        if day:
            load[day] += 1

    non_cancelled: list[Injection] = []
    for row in rows:
        if row["status"] == "cancelled":
            continue
        day = row["scheduled_date"] or row["ideal_date"]
        non_cancelled.append(
            Injection(
                patient_id=row["patient_id"],
                patient_name=row["patient_name"],
                ideal_date=date.fromisoformat(row["ideal_date"]),
                scheduled_date=date.fromisoformat(day),
                tolerance=row["tolerance"] or 0,
            )
        )
    metrics_raw = compute_metrics(non_cancelled)

    counts = {"pending": 0, "done": 0, "cancelled": 0}
    for row in rows:
        if row["status"] in counts:
            counts[row["status"]] += 1
    today = get_today_payload(conn)

    metrics = {
        "total_injections": counts["pending"] + counts["done"],
        "pending": counts["pending"],
        "done": counts["done"],
        "cancelled": counts["cancelled"],
        "max_load": int(metrics_raw["max_load"]),
        "avg_load": round(float(metrics_raw["avg_load"]), 6),
        "std_load": round(float(metrics_raw["std_load"]), 6),
        "imbalance": round(float(metrics_raw["imbalance"]), 6),
        "today_total": today["total"],
        "today_done": today["done"],
        "today_pending": today["pending"],
    }

    flat: list[dict[str, Any]] = []
    by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    all_dates: set[str] = set()
    for row in rows:
        day = row["scheduled_date"] or row["ideal_date"]
        if not day:
            continue
        all_dates.add(day)
        item = _injection_dict(row)
        flat.append(item)
        by_day[day].append(item)

    days: list[dict[str, Any]] = []
    if all_dates:
        ordered_dates = sorted(all_dates)
        first = date.fromisoformat(ordered_dates[0])
        last = date.fromisoformat(ordered_dates[-1])
        week_start = first - timedelta(days=first.weekday())
        week_end = last + timedelta(days=6 - last.weekday())
        for offset in range((week_end - week_start).days + 1):
            current = week_start + timedelta(days=offset)
            iso = current.isoformat()
            day_load = int(load.get(iso, 0))
            days.append(
                {
                    "date": iso,
                    "weekday": current.weekday(),
                    "weekday_name": WEEKDAY_NAMES[current.weekday()],
                    "load": day_load,
                    "high_load": day_load > limit,
                    "injections": by_day.get(iso, []),
                }
            )
    else:
        today_date = date.today()
        week_start = today_date - timedelta(days=today_date.weekday())

    payload: dict[str, Any] = {
        "week_start": week_start.isoformat(),
        "max_per_day": limit,
        "needs_rebuild": get_setting(conn, "needs_rebuild", "0") == "1",
        "today": today,
        "metrics": metrics,
        "days": days,
        "injections": flat,
    }
    if on_date is not None:
        summary = get_today_payload(conn, on_date)
        iso = summary["date"]
        day_load = int(load.get(iso, 0))
        payload["on_date"] = summary
        payload["injections"] = summary["items"]
        payload["days"] = [
            {
                "date": iso,
                "weekday": on_date.weekday(),
                "weekday_name": WEEKDAY_NAMES[on_date.weekday()],
                "load": day_load,
                "high_load": day_load > limit,
                "injections": summary["items"],
            }
        ]
    return payload
