"""Веб-обёртка для nurse-injection-scheduler (FastAPI + uvicorn).

Приложение не меняет CLI и алгоритмы: оно запускает существующие команды
``python -m scheduler demo`` и ``scripts/benchmark.py``, а затем отдаёт
готовые файлы из ``output/`` по HTTP.

Локальный запуск::

    uvicorn app:app --host 0.0.0.0 --port 8000

или::

    python app.py
"""

from __future__ import annotations

import html
import json
import logging
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

ROOT = Path(__file__).resolve().parent
SRC_DIR = ROOT / "src"
OUTPUT_DIR = ROOT / "output"
BENCHMARK_SCRIPT = ROOT / "scripts" / "benchmark.py"

# Пакет лежит в src/ и не устанавливается в buildCommand Render,
# поэтому добавляем src в sys.path для прямых импортов в процессе сервера.
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

DEMO_TIMEOUT_SEC = 60.0
BENCHMARK_TIMEOUT_SEC = 120.0
BENCHMARK_SIZES = ("10", "20", "30")
BENCHMARK_TIME_LIMIT_SEC = 5.0

STATIC_MEDIA_TYPES = {
    ".png": "image/png",
    ".ics": "text/calendar; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".json": "application/json",
    ".txt": "text/plain; charset=utf-8",
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("scheduler.web")

app = FastAPI(
    title="Nurse Injection Scheduler",
    description=(
        "Веб-обёртка над CLI nurse-injection-scheduler: календарь уколов, "
        "метрики, бенчмарк и статические файлы."
    ),
    version="0.1.0",
)

_demo_lock = threading.RLock()
_benchmark_lock = threading.Lock()


class CommandError(RuntimeError):
    """Ошибка запуска внешней CLI-команды."""


def _subprocess_env() -> dict[str, str]:
    """Окружение для дочернего процесса: src в PYTHONPATH и Agg-бэкенд."""
    env = os.environ.copy()
    pythonpath = env.get("PYTHONPATH", "")
    parts = [part for part in pythonpath.split(os.pathsep) if part]
    if str(SRC_DIR) not in parts:
        parts.insert(0, str(SRC_DIR))
    env["PYTHONPATH"] = os.pathsep.join(parts)
    env.setdefault("MPLBACKEND", "Agg")
    return env


def _run_command(
    command: list[str], timeout_sec: float
) -> subprocess.CompletedProcess[str]:
    """Запустить команду, не давая ей уронить сервер."""
    logger.info("Запуск команды: %s", " ".join(command))
    try:
        return subprocess.run(
            command,
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_subprocess_env(),
            timeout=timeout_sec,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        message = (
            f"Команда превысила лимит {timeout_sec:g} с: {' '.join(command)}"
        )
        raise CommandError(message) from exc
    except OSError as exc:
        message = f"Не удалось запустить команду {' '.join(command)}: {exc}"
        raise CommandError(message) from exc


def _command_error(
    name: str, result: subprocess.CompletedProcess[str]
) -> CommandError:
    """Собрать понятное сообщение об ошибке из результата команды."""
    details = (result.stderr or result.stdout or "").strip()
    if len(details) > 2000:
        details = details[-2000:]
    message = f"{name} завершилась с кодом {result.returncode}."
    if details:
        message += f" Подробности: {details}"
    return CommandError(message)


def run_demo(output_dir: str | Path | None = None) -> None:
    """Идемпотентно запустить ``python -m scheduler demo --output output/``."""
    target = OUTPUT_DIR if output_dir is None else Path(output_dir)
    command = [
        sys.executable,
        "-m",
        "scheduler",
        "demo",
        "--output",
        str(target),
    ]
    with _demo_lock:
        result = _run_command(command, DEMO_TIMEOUT_SEC)
        if result.returncode != 0:
            raise _command_error("Команда demo", result)
        logger.info("Demo завершена успешно: %s", target)


def compute_demo_metrics() -> dict[str, Any]:
    """Посчитать метрики демо-расписания напрямую через пакет scheduler."""
    # Импорт внутри функции: не загружаем matplotlib при старте сервера.
    from scheduler.cli import build_demo_data, parse_input
    from scheduler.generator import generate_all
    from scheduler.greedy import greedy_schedule

    data = build_demo_data()
    prescriptions, settings = parse_input(data)
    injections = generate_all(prescriptions)
    schedule = greedy_schedule(injections, settings["max_per_day"])
    if schedule is None:  # pragma: no cover - greedy всегда возвращает расписание
        raise CommandError("Greedy-алгоритм не вернул расписание для демо-данных")
    conflicts = sum(1 for injection in schedule.injections if injection.conflict)
    imbalance = schedule.max_load - schedule.avg_load
    return {
        "total_injections": len(schedule.injections),
        "max_load": int(schedule.max_load),
        "avg_load": round(float(schedule.avg_load), 6),
        "std_load": round(float(schedule.std_load), 6),
        "imbalance": round(float(imbalance), 6),
        "conflicts": int(conflicts),
    }


def _error_page(message: str) -> str:
    """HTML-страница с понятным сообщением об ошибке."""
    safe = html.escape(message)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="ru">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        "  <title>Ошибка — nurse-injection-scheduler</title>\n"
        "  <style>\n"
        "    body { font-family: system-ui, sans-serif; margin: 2rem; color: #222; }\n"
        "    pre { white-space: pre-wrap; background: #f6f6f6; padding: 1rem;"
        " border-radius: 8px; }\n"
        "  </style>\n"
        "</head>\n"
        "<body>\n"
        "  <h1>Не удалось построить расписание</h1>\n"
        "  <p>Команда демо завершилась с ошибкой. Подробности:</p>\n"
        f"  <pre>{safe}</pre>\n"
        "</body>\n"
        "</html>\n"
    )


@app.get("/", response_class=HTMLResponse)
def calendar_page() -> HTMLResponse:
    """Запустить демо и вернуть HTML-календарь из output/calendar.html."""
    try:
        with _demo_lock:
            run_demo()
            calendar_path = OUTPUT_DIR / "calendar.html"
            if not calendar_path.is_file():
                raise CommandError(
                    f"Файл календаря не найден: {calendar_path}"
                )
            content = calendar_path.read_text(encoding="utf-8")
    except (CommandError, OSError) as exc:
        logger.error("Ошибка при построении HTML-календаря: %s", exc)
        return HTMLResponse(content=_error_page(str(exc)), status_code=500)
    return HTMLResponse(content=content)


@app.get("/metrics")
def metrics() -> JSONResponse:
    """Запустить демо и вернуть JSON с метриками greedy-расписания."""
    try:
        with _demo_lock:
            run_demo()
            payload = compute_demo_metrics()
    except (CommandError, OSError, ValueError) as exc:
        logger.error("Ошибка при расчёте метрик: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})
    return JSONResponse(content=payload)


@app.get("/benchmark")
def benchmark() -> JSONResponse:
    """Запустить бенчмарк (sizes 10 20 30) и вернуть benchmark_results.json."""
    command = [
        sys.executable,
        str(BENCHMARK_SCRIPT),
        "--sizes",
        *BENCHMARK_SIZES,
        "--time-limit",
        str(BENCHMARK_TIME_LIMIT_SEC),
        "--output",
        str(OUTPUT_DIR),
    ]
    try:
        with _benchmark_lock:
            result = _run_command(command, BENCHMARK_TIMEOUT_SEC)
            if result.returncode != 0:
                raise _command_error("Команда benchmark", result)
            results_path = OUTPUT_DIR / "benchmark_results.json"
            raw = results_path.read_text(encoding="utf-8")
            data = json.loads(raw)
    except (CommandError, OSError, json.JSONDecodeError) as exc:
        logger.error("Ошибка при выполнении бенчмарка: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})
    logger.info("Бенчмарк завершён, замеров: %s", len(data) if isinstance(data, list) else "?")
    return JSONResponse(content=data)


@app.get("/health")
def health() -> dict[str, str]:
    """Health check для Render."""
    return {"status": "ok"}


@app.api_route("/static/{filename}", methods=["GET", "HEAD"])
def static_file(filename: str) -> FileResponse:
    """Отдать файл из output/ (календарь, графики, ICS, JSON)."""
    if (
        not filename
        or filename.startswith(".")
        or Path(filename).name != filename
    ):
        raise HTTPException(status_code=404, detail="Файл не найден")
    path = OUTPUT_DIR / filename
    try:
        path.resolve().relative_to(OUTPUT_DIR.resolve())
    except (OSError, ValueError):
        raise HTTPException(status_code=404, detail="Файл не найден")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Файл не найден")
    media_type = STATIC_MEDIA_TYPES.get(
        path.suffix.lower(), "application/octet-stream"
    )
    if path.suffix.lower() == ".ics":
        # Браузер скачивает файл календаря, а не показывает его текстом.
        return FileResponse(path, media_type=media_type, filename=path.name)
    return FileResponse(path, media_type=media_type)


def main() -> None:
    """Точка входа для ``python app.py``: слушать 0.0.0.0:$PORT."""
    import uvicorn

    try:
        port = int(os.environ.get("PORT", "8000"))
    except ValueError:
        logger.warning("Некорректный PORT=%r, используется 8000", os.environ.get("PORT"))
        port = 8000
    uvicorn.run(app, host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
