"""Календарь расписания: текст, HTML и iCalendar (ICS)."""

from __future__ import annotations

import html
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .metrics import effective_date
from .models import Injection, Schedule

WEEKDAYS = (
    "Понедельник",
    "Вторник",
    "Среда",
    "Четверг",
    "Пятница",
    "Суббота",
    "Воскресенье",
)
DEFAULT_MAX_PER_DAY = 8


def _calendar_period(schedule: Schedule, week_start: date) -> tuple[date, date]:
    """Вернуть границы календаря: полные недели от ``week_start``."""
    scheduled_days = [effective_date(injection) for injection in schedule.injections]
    if not scheduled_days:
        return week_start, week_start + timedelta(days=6)
    start = min(week_start, min(scheduled_days))
    last = max(scheduled_days)
    weeks = (last - start).days // 7 + 1
    return start, start + timedelta(days=weeks * 7 - 1)


def _iter_days(start: date, end: date) -> list[date]:
    """Список дат от ``start`` до ``end`` включительно."""
    return [start + timedelta(days=offset) for offset in range((end - start).days + 1)]


def _patients_by_day(
    schedule: Schedule,
) -> dict[date, list[tuple[str, str, int]]]:
    """Сгруппировать пациентов по дням с подсчётом числа уколов."""
    grouped: dict[date, dict[tuple[str, str], int]] = {}
    for injection in schedule.injections:
        day = effective_date(injection)
        bucket = grouped.setdefault(day, {})
        key = (injection.patient_id, injection.patient_name)
        bucket[key] = bucket.get(key, 0) + 1

    result: dict[date, list[tuple[str, str, int]]] = {}
    for day, bucket in grouped.items():
        result[day] = [
            (patient_id, patient_name, count)
            for (patient_id, patient_name), count in bucket.items()
        ]
    return result


def _patients_text(entries: list[tuple[str, str, int]]) -> str:
    """Строка со списком пациентов для таблицы."""
    if not entries:
        return "—"
    parts: list[str] = []
    for patient_id, patient_name, count in entries:
        label = f"{patient_name} ({patient_id})"
        if count > 1:
            label += f" ×{count}"
        parts.append(label)
    return ", ".join(parts)


def to_text_calendar(schedule: Schedule, week_start: date) -> str:
    """Построить текстовую таблицу расписания по дням.

    Таблица охватывает полные недели от ``week_start`` до последнего дня
    с уколом. Дни без уколов показываются с нагрузкой 0.
    """
    start, end = _calendar_period(schedule, week_start)
    patients = _patients_by_day(schedule)
    lines = [
        "Расписание уколов",
        f"Период: {start.isoformat()} — {end.isoformat()}",
        "",
        "| День недели | Дата | Нагрузка | Пациенты |",
        "|---|---|---|---|",
    ]
    for day in _iter_days(start, end):
        load = schedule.load.get(day, 0)
        lines.append(
            f"| {WEEKDAYS[day.weekday()]} | {day.isoformat()} | {load} | "
            f"{_patients_text(patients.get(day, []))} |"
        )
    lines.extend(
        [
            "",
            f"Всего уколов: {len(schedule.injections)} | "
            f"Макс. нагрузка: {schedule.max_load} | "
            f"Средняя нагрузка: {schedule.avg_load:.2f}",
        ]
    )
    return "\n".join(lines)


def _css_class(load: int, max_per_day: int) -> str:
    """CSS-класс строки по нагрузке."""
    if load > max_per_day:
        return "overloaded"
    if load == max_per_day and load > 0:
        return "full"
    if load == 0:
        return "empty"
    return "normal"


def _summary_card(label: str, value: str) -> str:
    """HTML-карточка с одним показателем."""
    return (
        '<div class="card">'
        f'<div class="card-label">{html.escape(label)}</div>'
        f'<div class="card-value">{html.escape(value)}</div>'
        "</div>"
    )


def _html_styles() -> str:
    """Встроенные CSS-стили HTML-календаря."""
    return """
    :root { color-scheme: light; }
    * { box-sizing: border-box; }
    body {
      margin: 0; padding: 28px;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
      background: #f3f6fb; color: #172033;
    }
    .page { max-width: 1180px; margin: 0 auto; }
    h1 { margin: 0 0 6px; font-size: 28px; }
    .subtitle { margin: 0 0 20px; color: #5b6b84; }
    .cards { display: flex; flex-wrap: wrap; gap: 12px; margin-bottom: 18px; }
    .card {
      background: #fff; border: 1px solid #dce4f0; border-radius: 12px;
      padding: 12px 16px; min-width: 150px; box-shadow: 0 2px 8px rgba(23,32,51,.04);
    }
    .card-label { font-size: 12px; color: #65758f; margin-bottom: 4px; }
    .card-value { font-size: 20px; font-weight: 700; }
    .legend { display: flex; flex-wrap: wrap; gap: 16px; margin: 0 0 12px; font-size: 13px; color: #4b5b75; }
    .legend span::before {
      content: ""; display: inline-block; width: 12px; height: 12px;
      margin-right: 6px; vertical-align: -1px; border-radius: 3px; border: 1px solid #cbd5e1;
    }
    .legend .l-over::before { background: #fde2e2; border-color: #ef4444; }
    .legend .l-full::before { background: #fff1cc; border-color: #eab308; }
    .legend .l-normal::before { background: #e7f0ff; border-color: #93b4ef; }
    .legend .l-empty::before { background: #f8fafc; }
    .table-wrap { overflow-x: auto; background: #fff; border: 1px solid #dce4f0; border-radius: 12px; }
    table { width: 100%; border-collapse: collapse; font-size: 14px; }
    th {
      text-align: left; padding: 12px 14px; background: #eaf0fa; color: #2b3b55;
      font-size: 13px; letter-spacing: .02em; border-bottom: 1px solid #dce4f0;
    }
    td { padding: 11px 14px; border-bottom: 1px solid #edf1f7; vertical-align: top; }
    tr:last-child td { border-bottom: none; }
    td.load { font-weight: 700; text-align: center; width: 104px; }
    th:nth-child(1) { width: 150px; }
    th:nth-child(2) { width: 130px; }
    tr.overloaded { background: #fde8e8; }
    tr.overloaded td.load { color: #b91c1c; }
    tr.overloaded td:first-child { box-shadow: inset 4px 0 0 #dc2626; }
    tr.full { background: #fff7df; }
    tr.empty { color: #94a3b8; background: #fbfdff; }
    tr.normal td.load { color: #1d4ed8; }
    .footer { margin-top: 14px; font-size: 12px; color: #7b8aa3; }
    """
    return "\n".join(line.strip() for line in _html_styles().strip().splitlines())


def to_html_calendar(
    schedule: Schedule,
    week_start: date,
    filename: str = "calendar.html",
    max_per_day: int = DEFAULT_MAX_PER_DAY,
) -> Path:
    """Сохранить HTML-календарь с подсветкой перегруженных дней.

    День считается перегруженным и подсвечивается красным, если его
    нагрузка строго больше ``max_per_day``. День с нагрузкой ровно
    ``max_per_day`` выделяется жёлтым как заполненный до лимита.

    Args:
        schedule: Расписание с датами уколов.
        week_start: Дата, с которой начинается календарь.
        filename: Путь к HTML-файлу.
        max_per_day: Лимит уколов в день для цветовой подсветки.

    Returns:
        Путь к сохранённому файлу.
    """
    if max_per_day < 1:
        raise ValueError("max_per_day должен быть >= 1")

    start, end = _calendar_period(schedule, week_start)
    patients = _patients_by_day(schedule)
    rows: list[str] = []
    for day in _iter_days(start, end):
        load = schedule.load.get(day, 0)
        css_class = _css_class(load, max_per_day)
        patient_text = html.escape(_patients_text(patients.get(day, [])))
        rows.append(
            f'<tr class="{css_class}">'
            f"<td>{WEEKDAYS[day.weekday()]}</td>"
            f"<td>{day.isoformat()}</td>"
            f'<td class="load">{load}</td>'
            f'<td class="patients">{patient_text}</td>'
            "</tr>"
        )

    overloaded_days = sum(
        1 for load in schedule.load.values() if load > max_per_day
    )
    conflicts = sum(1 for injection in schedule.injections if injection.conflict)
    cards = "".join(
        [
            _summary_card("Период", f"{start.strftime('%d.%m.%Y')} — {end.strftime('%d.%m.%Y')}"),
            _summary_card("Всего уколов", str(len(schedule.injections))),
            _summary_card("Макс. нагрузка", f"{schedule.max_load} из {max_per_day}"),
            _summary_card("Средняя нагрузка", f"{schedule.avg_load:.2f}"),
            _summary_card("Перегруженные дни", str(overloaded_days)),
            _summary_card("Конфликты", str(conflicts)),
        ]
    )

    document = f"""<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Расписание уколов</title>
  <style>
{_html_styles()}
  </style>
</head>
<body>
  <div class="page">
    <h1>Расписание уколов</h1>
    <p class="subtitle">Период: {start.isoformat()} — {end.isoformat()}. Лимит уколов в день: {max_per_day}.</p>
    <div class="cards">{cards}</div>
    <div class="legend">
      <span class="l-normal">В пределах лимита</span>
      <span class="l-full">Ровно на лимите</span>
      <span class="l-over">Перегрузка: больше {max_per_day}</span>
      <span class="l-empty">Нет уколов</span>
    </div>
    <div class="table-wrap">
      <table>
        <thead>
          <tr><th>День недели</th><th>Дата</th><th>Нагрузка</th><th>Пациенты</th></tr>
        </thead>
        <tbody>
          {''.join(rows)}
        </tbody>
      </table>
    </div>
    <p class="footer">Сформировано программой nurse-injection-scheduler.</p>
  </div>
</body>
</html>
"""
    path = Path(filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(document, encoding="utf-8")
    return path


def _escape_ics_text(value: str) -> str:
    """Экранировать текст по правилам RFC 5545."""
    return (
        value.replace("\\", "\\\\")
        .replace("\n", "\\n")
        .replace(";", "\\;")
        .replace(",", "\\,")
    )


def _fold_ics_line(line: str, limit: int = 75) -> str:
    """Сложить строку iCalendar по 75 октетов без разрыва UTF-8."""
    if len(line.encode("utf-8")) <= limit:
        return line
    chunks: list[str] = []
    current = ""
    current_bytes = 0
    max_bytes = limit
    for char in line:
        char_bytes = len(char.encode("utf-8"))
        if current and current_bytes + char_bytes > max_bytes:
            chunks.append(current)
            current = char
            current_bytes = char_bytes
            max_bytes = limit - 1
        else:
            current += char
            current_bytes += char_bytes
    chunks.append(current)
    return "\r\n ".join(chunks)


def _ics_event_lines(
    injection: Injection, index: int, stamp: str
) -> list[str]:
    """Строки одного VEVENT для укола."""
    day = effective_date(injection)
    next_day = day + timedelta(days=1)
    shift = (day - injection.ideal_date).days
    summary = _escape_ics_text(
        f"Укол: {injection.patient_name} ({injection.patient_id})"
    )
    description = _escape_ics_text(
        f"Пациент: {injection.patient_name} ({injection.patient_id})\n"
        f"Идеальная дата: {injection.ideal_date.isoformat()}\n"
        f"Фактическая дата: {day.isoformat()}\n"
        f"Сдвиг: {shift:+d} дн.\n"
        f"Конфликт: {'да' if injection.conflict else 'нет'}"
    )
    return [
        "BEGIN:VEVENT",
        f"UID:injection-{day:%Y%m%d}-{index:04d}@nurse-injection-scheduler",
        f"DTSTAMP:{stamp}",
        f"DTSTART;VALUE=DATE:{day:%Y%m%d}",
        f"DTEND;VALUE=DATE:{next_day:%Y%m%d}",
        f"SUMMARY:{summary}",
        f"DESCRIPTION:{description}",
        "STATUS:CONFIRMED",
        "TRANSP:TRANSPARENT",
        "END:VEVENT",
    ]


def to_ics(schedule: Schedule, filename: str = "schedule.ics") -> Path:
    """Сохранить расписание в формате iCalendar (RFC 5545).

    Каждый укол становится событием VEVENT на весь день с
    ``DTSTART;VALUE=DATE``. Файл использует кодировку UTF-8 и переводы
    строк CRLF, поэтому открывается в Google Calendar и Outlook.
    """
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//nurse-injection-scheduler//Nurse Injection Scheduler 0.1//RU",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape_ics_text('Расписание уколов')}",
    ]
    for index, injection in enumerate(schedule.injections):
        lines.extend(_ics_event_lines(injection, index, stamp))
    lines.append("END:VCALENDAR")

    content = "\r\n".join(_fold_ics_line(line) for line in lines) + "\r\n"
    path = Path(filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(content)
    return path
