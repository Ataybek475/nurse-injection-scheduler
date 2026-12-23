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
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any, Iterator

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

ROOT = Path(__file__).resolve().parent
SRC_DIR = ROOT / "src"
OUTPUT_DIR = ROOT / "output"
BENCHMARK_SCRIPT = ROOT / "scripts" / "benchmark.py"
TEMPLATES_DIR = ROOT / "templates"
INDEX_TEMPLATE = TEMPLATES_DIR / "index.html"
DB_PATH = Path(
    os.environ.get("SCHEDULER_DB_PATH") or (ROOT / "data" / "app.db")
)

# Пакет лежит в src/ и не устанавливается в buildCommand Render,
# поэтому добавляем src в sys.path для прямых импортов в процессе сервера.
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import storage  # noqa: E402  (модуль лежит рядом с app.py)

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
        "Интерактивный планировщик уколов для медсестры: назначения, "
        "календарь, статусы выполнения, метрики, бенчмарк и статические файлы."
    ),
    version="0.3.0",
)

_demo_lock = threading.RLock()
_benchmark_lock = threading.Lock()
_db_lock = threading.RLock()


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


@contextmanager
def _db_connection() -> Iterator[Any]:
    """Открыть SQLite-базу под блокировкой и закрыть после запроса."""
    with _db_lock:
        conn = storage.open_db(DB_PATH)
        try:
            yield conn
        finally:
            conn.close()


async def _read_json(request: Request) -> Any:
    """Прочитать JSON-тело запроса; пустое тело вернуть как пустой словарь."""
    raw = await request.body()
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(
            status_code=400, detail="Некорректный JSON в теле запроса"
        ) from exc


def _parse_int_param(raw: str, name: str) -> int:
    """Разобрать целочисленный query-параметр или вернуть 400."""
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=400, detail=f"Параметр '{name}' должен быть целым числом"
        ) from exc


def _parse_float_param(raw: str, name: str) -> float:
    """Разобрать числовой query-параметр или вернуть 400."""
    try:
        return float(raw)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=400, detail=f"Параметр '{name}' должен быть числом"
        ) from exc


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
    """Посчитать метрики демо-расписания напрямую через пакет scheduler.

    Жёсткого лимита и конфликтов больше нет: возвращаются только
    равномерность распределения (max/avg/std/imbalance).
    """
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
    imbalance = schedule.max_load - schedule.avg_load
    return {
        "total_injections": len(schedule.injections),
        "max_load": int(schedule.max_load),
        "avg_load": round(float(schedule.avg_load), 6),
        "std_load": round(float(schedule.std_load), 6),
        "imbalance": round(float(imbalance), 6),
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
    """Вернуть интерактивную HTML-страницу медсестры (templates/index.html)."""
    try:
        content = INDEX_TEMPLATE.read_text(encoding="utf-8")
    except OSError as exc:
        logger.error("Не удалось прочитать шаблон интерфейса: %s", exc)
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


@app.get("/api/prescriptions")
def api_list_prescriptions() -> JSONResponse:
    """Список всех назначений (активных и отменённых)."""
    with _db_connection() as conn:
        return JSONResponse(content=storage.list_prescriptions(conn))


@app.post("/api/prescriptions", status_code=201)
async def api_create_prescription(request: Request) -> JSONResponse:
    """Добавить новое назначение и предварительные уколы."""
    payload = await _read_json(request)
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=400, detail="Тело запроса должно быть JSON-объектом"
        )
    try:
        from scheduler.models import Prescription

        presc = Prescription.from_dict(payload)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    with _db_connection() as conn:
        created = storage.add_prescription(conn, presc)
    return JSONResponse(status_code=201, content=created)


@app.delete("/api/prescriptions/{prescription_id}")
def api_delete_prescription(prescription_id: int) -> JSONResponse:
    """Отменить назначение (статус cancelled)."""
    with _db_connection() as conn:
        updated = storage.cancel_prescription(conn, prescription_id)
    if updated is None:
        raise HTTPException(status_code=404, detail="Назначение не найдено")
    return JSONResponse(content=updated)


@app.patch("/api/injections/{injection_id}/status")
async def api_update_injection_status(
    injection_id: int, request: Request
) -> JSONResponse:
    """Отметить укол как done / pending / cancelled."""
    payload = await _read_json(request)
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=400, detail="Тело запроса должно быть JSON-объектом"
        )
    status = payload.get("status")
    if not isinstance(status, str) or not status:
        raise HTTPException(
            status_code=400,
            detail="Поле 'status' обязательно: done, pending или cancelled",
        )
    try:
        with _db_connection() as conn:
            updated = storage.update_injection_status(conn, injection_id, status)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Укол не найден")
    return JSONResponse(content=updated)


@app.get("/api/schedule")
def api_schedule(on_date: str | None = None) -> JSONResponse:
    """Текущее расписание: дни, уколы, статусы и метрики.

    Необязательный query-параметр ``on_date=YYYY-MM-DD`` фильтрует дни и
    уколы на указанную дату и добавляет сводку ``on_date``.
    """
    target: date | None = None
    if on_date is not None:
        try:
            target = date.fromisoformat(on_date)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail="Параметр 'on_date' должен быть датой в формате YYYY-MM-DD",
            ) from exc
    with _db_connection() as conn:
        payload = storage.schedule_payload(conn, on_date=target)
    return JSONResponse(content=payload)


@app.get("/api/today")
def api_today() -> JSONResponse:
    """Уколы на сегодня: ``{date, total, done, pending, items}``."""
    with _db_connection() as conn:
        payload = storage.get_today_payload(conn)
    return JSONResponse(content=payload)


@app.get("/api/settings")
def api_get_settings() -> JSONResponse:
    """Настройки интерфейса: ориентир высокой нагрузки и флаг пересчёта."""
    with _db_connection() as conn:
        return JSONResponse(content=storage.get_settings(conn))


@app.post("/api/settings")
async def api_set_settings(request: Request) -> JSONResponse:
    """Сохранить ориентир высокой нагрузки ``max_per_day`` (не ограничение)."""
    payload = await _read_json(request)
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=400, detail="Тело запроса должно быть JSON-объектом"
        )
    try:
        with _db_connection() as conn:
            settings = storage.set_max_per_day(conn, payload.get("max_per_day"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse(content=settings)


@app.post("/api/schedule/rebuild")
async def api_rebuild_schedule(request: Request) -> JSONResponse:
    """Пересчитать расписание по активным назначениям (greedy или exact)."""
    payload = await _read_json(request)
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=400, detail="Тело запроса должно быть JSON-объектом"
        )
    algorithm: Any = payload.get("algorithm", "greedy")
    max_per_day: Any = payload.get("max_per_day")
    time_limit: Any = payload.get("time_limit")

    query = request.query_params
    if "algorithm" in query:
        algorithm = query["algorithm"]
    if "max_per_day" in query:
        max_per_day = _parse_int_param(query["max_per_day"], "max_per_day")
    if "time_limit" in query:
        time_limit = _parse_float_param(query["time_limit"], "time_limit")

    if not isinstance(algorithm, str) or algorithm.lower() not in ("greedy", "exact"):
        raise HTTPException(
            status_code=400, detail="algorithm должен быть 'greedy' или 'exact'"
        )
    algorithm = algorithm.lower()
    time_limit_sec = 5.0 if time_limit is None else time_limit
    if (
        isinstance(time_limit_sec, bool)
        or not isinstance(time_limit_sec, (int, float))
        or time_limit_sec < 0
    ):
        raise HTTPException(
            status_code=400, detail="time_limit должен быть числом >= 0"
        )
    try:
        with _db_connection() as conn:
            result = storage.rebuild_schedule(
                conn,
                algorithm=algorithm,
                max_per_day=max_per_day,
                time_limit_sec=float(time_limit_sec),
            )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse(content=result)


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
