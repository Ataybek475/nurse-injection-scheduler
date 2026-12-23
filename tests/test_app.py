"""Тесты веб-обёртки FastAPI (app.py)."""

from __future__ import annotations

import json
import sqlite3
import subprocess
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app as app_module
from app import app


@pytest.fixture(scope="module")
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="module", autouse=True)
def generated_output() -> None:
    """Один раз сгенерировать output/ до начала тестов модуля."""
    app_module.run_demo()


@pytest.fixture()
def db_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    """Клиент с отдельной пустой SQLite-базой для каждого теста."""
    db_path = tmp_path / "data" / "app.db"
    monkeypatch.setattr(app_module, "DB_PATH", db_path)
    with TestClient(app) as test_client:
        yield test_client


def _prescription(**overrides: object) -> dict[str, object]:
    """Шаблон корректного назначения для POST /api/prescriptions."""
    payload: dict[str, object] = {
        "patient_id": "P100",
        "patient_name": "Тестов Т.Т.",
        "start_date": "2026-03-03",
        "interval_days": 1,
        "injection_count": 5,
        "tolerance": 1,
    }
    payload.update(overrides)
    return payload


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_calendar(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Расписание уколов" in response.text
    # Интерактивные блоки: форма добавления, кнопки пересчёта, календарь.
    assert 'id="add-form"' in response.text
    assert 'name="start_date"' in response.text
    assert 'name="injection_count"' in response.text
    assert 'name="tolerance"' in response.text
    assert "На сегодня —" in response.text
    assert 'id="today-card"' in response.text
    assert 'id="today-list"' in response.text
    assert "На сегодня уколов не назначено" in response.text
    assert "Дата окончания (ориентировочно):" in response.text
    assert "Пересчитать расписание (greedy)" in response.text
    assert "Точный пересчёт (exact)" in response.text
    assert 'id="calendar"' in response.text
    assert "/api/schedule" in response.text
    assert "/api/today" in response.text
    assert "Перегруженные дни" not in response.text
    assert "Конфликты" not in response.text


def test_metrics(client: TestClient) -> None:
    response = client.get("/metrics")
    assert response.status_code == 200
    payload = response.json()
    for key in (
        "total_injections",
        "max_load",
        "avg_load",
        "std_load",
        "imbalance",
    ):
        assert key in payload
    assert "conflicts" not in payload
    assert "overloaded_days" not in payload
    assert payload["total_injections"] == 82
    assert payload["max_load"] == 6
    assert isinstance(payload["avg_load"], float)
    assert isinstance(payload["std_load"], float)
    assert isinstance(payload["imbalance"], float)


def test_static_png(client: TestClient) -> None:
    response = client.get("/static/load_chart.png")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/png")
    assert response.content.startswith(b"\x89PNG")


def test_static_ics(client: TestClient) -> None:
    response = client.get("/static/schedule.ics")
    assert response.status_code == 200
    assert response.content.startswith(b"BEGIN:VCALENDAR")
    assert b"END:VCALENDAR" in response.content


def test_static_missing_file(client: TestClient) -> None:
    response = client.get("/static/missing.png")
    assert response.status_code == 404


def test_static_path_traversal(client: TestClient) -> None:
    response = client.get("/static/..%2Fapp.py")
    assert response.status_code == 404


def test_error_handling(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess:
        return subprocess.CompletedProcess(
            args=("python", "-m", "scheduler", "demo"),
            returncode=1,
            stdout="",
            stderr="CLI упал специально для теста",
        )

    monkeypatch.setattr(app_module.subprocess, "run", failing_run)

    # Интерактивная страница отдаётся из шаблона и не зависит от CLI.
    page_response = client.get("/")
    assert page_response.status_code == 200
    assert "Расписание уколов" in page_response.text

    metrics_response = client.get("/metrics")
    assert metrics_response.status_code == 500
    assert "error" in metrics_response.json()
    assert "завершилась с кодом 1" in metrics_response.json()["error"]


def test_calendar_template_missing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(app_module, "INDEX_TEMPLATE", tmp_path / "missing.html")
    response = client.get("/")
    assert response.status_code == 500
    assert "text/html" in response.headers["content-type"]
    assert "Не удалось построить расписание" in response.text


def test_command_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    def timeout_run(*args: object, **kwargs: object) -> object:
        raise subprocess.TimeoutExpired(cmd="demo", timeout=1)

    monkeypatch.setattr(app_module.subprocess, "run", timeout_run)
    with pytest.raises(app_module.CommandError, match="превысила лимит"):
        app_module.run_demo()


def test_command_os_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def os_error_run(*args: object, **kwargs: object) -> object:
        raise OSError("нет такого файла")

    monkeypatch.setattr(app_module.subprocess, "run", os_error_run)
    with pytest.raises(app_module.CommandError, match="Не удалось запустить"):
        app_module.run_demo()


def test_benchmark(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    fake_results = [
        {
            "n_patients": 10,
            "n_injections": 34,
            "greedy_time": 0.0003,
            "exact_time": 0.0017,
            "greedy_max_load": 3,
            "exact_max_load": 2,
            "exact_status": "ok",
        }
    ]
    monkeypatch.setattr(app_module, "OUTPUT_DIR", tmp_path)

    def fake_run(
        command: list[str], timeout_sec: float
    ) -> subprocess.CompletedProcess[str]:
        assert "--sizes" in command
        assert "10" in command and "20" in command and "30" in command
        (tmp_path / "benchmark_results.json").write_text(
            json.dumps(fake_results), encoding="utf-8"
        )
        return subprocess.CompletedProcess(
            args=command, returncode=0, stdout="ok", stderr=""
        )

    monkeypatch.setattr(app_module, "_run_command", fake_run)
    response = client.get("/benchmark")
    assert response.status_code == 200
    assert response.json() == fake_results


def test_benchmark_error(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(app_module, "OUTPUT_DIR", tmp_path)

    def failing_run(
        command: list[str], timeout_sec: float
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args=command, returncode=2, stdout="", stderr="benchmark failed"
        )

    monkeypatch.setattr(app_module, "_run_command", failing_run)
    response = client.get("/benchmark")
    assert response.status_code == 500
    assert "benchmark failed" in response.json()["error"]


def test_main_uses_port_env(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, object] = {}

    def fake_run(application: object, **kwargs: object) -> None:
        calls["app"] = application
        calls.update(kwargs)

    import uvicorn

    monkeypatch.setenv("PORT", "9123")
    monkeypatch.setattr(uvicorn, "run", fake_run)
    app_module.main()
    assert calls["app"] is app
    assert calls["host"] == "0.0.0.0"
    assert calls["port"] == 9123


def test_main_invalid_port_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, object] = {}

    def fake_run(application: object, **kwargs: object) -> None:
        calls.update(kwargs)

    import uvicorn

    monkeypatch.setenv("PORT", "не число")
    monkeypatch.setattr(uvicorn, "run", fake_run)
    app_module.main()
    assert calls["port"] == 8000


def test_api_prescriptions_seeded_from_demo(
    db_client: TestClient, tmp_path: Path
) -> None:
    response = db_client.get("/api/prescriptions")
    assert response.status_code == 200
    items = response.json()
    assert len(items) == 9
    assert items[0]["patient_id"] == "P001"
    assert items[0]["patient_name"] == "Иванов И.И."
    assert items[0]["start_date"] == "2026-03-03"
    assert items[0]["start"] == "2026-03-03"
    assert items[0]["end_date"] == "2026-03-15"
    assert items[0]["end"] == "2026-03-15"
    assert items[0]["interval_days"] == 2
    assert items[0]["injection_count"] == 7
    assert items[0]["tolerance"] == 1
    assert items[0]["status"] == "active"
    assert (tmp_path / "data" / "app.db").exists()

    schedule = db_client.get("/api/schedule").json()
    assert schedule["max_per_day"] == 8
    assert schedule["needs_rebuild"] is False
    assert schedule["week_start"] == "2026-03-02"
    assert len(schedule["days"]) == 21
    assert schedule["metrics"]["total_injections"] == 82
    assert schedule["metrics"]["pending"] == 82
    assert schedule["metrics"]["done"] == 0
    assert schedule["metrics"]["max_load"] == 6
    assert "overloaded_days" not in schedule["metrics"]
    assert "conflicts" not in schedule["metrics"]
    assert "today_total" in schedule["metrics"]
    assert "today_done" in schedule["metrics"]
    assert "today_pending" in schedule["metrics"]
    assert "today" in schedule

    # Повторное открытие базы не дублирует демо-данные.
    assert len(db_client.get("/api/prescriptions").json()) == 9


def test_api_schedule_structure(db_client: TestClient) -> None:
    schedule = db_client.get("/api/schedule").json()
    day = next(d for d in schedule["days"] if d["injections"])
    assert day["weekday_name"] in (
        "Понедельник",
        "Вторник",
        "Среда",
        "Четверг",
        "Пятница",
        "Суббота",
        "Воскресенье",
    )
    injection = day["injections"][0]
    for key in (
        "id",
        "prescription_id",
        "patient_id",
        "patient_name",
        "ideal_date",
        "scheduled_date",
        "status",
        "completed_at",
        "prescription_status",
        "interval_days",
        "injection_count",
        "tolerance",
    ):
        assert key in injection
    assert injection["status"] == "pending"
    assert injection["scheduled_date"] == day["date"]
    assert injection["conflict"] is False
    assert "high_load" in day


def test_api_create_prescription_auto_rebuilds_greedy(
    db_client: TestClient,
) -> None:
    before = db_client.get("/api/schedule").json()["metrics"]["total_injections"]
    response = db_client.post("/api/prescriptions", json=_prescription())
    assert response.status_code == 201
    created = response.json()
    assert created["id"] > 0
    assert created["patient_id"] == "P100"
    assert created["patient_name"] == "Тестов Т.Т."
    assert created["status"] == "active"
    assert created["start_date"] == "2026-03-03"
    assert created["interval_days"] == 1
    assert created["injection_count"] == 5
    assert created["end_date"] == "2026-03-07"
    assert created["tolerance"] == 1

    assert len(db_client.get("/api/prescriptions").json()) == 10
    schedule = db_client.get("/api/schedule").json()
    # Расписание пересчитано автоматически, ручной пересчёт не нужен.
    assert schedule["needs_rebuild"] is False
    assert schedule["metrics"]["total_injections"] == before + 5
    new_injections = [i for i in schedule["injections"] if i["patient_id"] == "P100"]
    assert len(new_injections) == 5
    assert all(i["status"] == "pending" for i in new_injections)
    # При интервале 1 день допуск фактически равен 0.
    assert all(i["scheduled_date"] == i["ideal_date"] for i in new_injections)


def test_api_create_five_injections_interval_two_end_plus_eight_days(
    db_client: TestClient,
) -> None:
    payload = {
        "patient_id": "P150",
        "patient_name": "Курсов К.К.",
        "start_date": "2026-03-03",
        "interval_days": 2,
        "injection_count": 5,
        "tolerance": 1,
    }
    response = db_client.post("/api/prescriptions", json=payload)
    assert response.status_code == 201
    created = response.json()
    assert created["injection_count"] == 5
    assert created["end_date"] == "2026-03-11"
    assert (
        date.fromisoformat(created["end_date"])
        - date.fromisoformat(created["start_date"])
    ).days == 8

    schedule = db_client.get("/api/schedule").json()
    injections = [i for i in schedule["injections"] if i["patient_id"] == "P150"]
    assert len(injections) == 5
    assert [i["ideal_date"] for i in injections] == [
        "2026-03-03",
        "2026-03-05",
        "2026-03-07",
        "2026-03-09",
        "2026-03-11",
    ]
    for item in injections:
        scheduled = date.fromisoformat(item["scheduled_date"])
        ideal = date.fromisoformat(item["ideal_date"])
        assert abs((scheduled - ideal).days) <= 1
    # Один пациент не получает два укола в один день.
    assert len({i["scheduled_date"] for i in injections}) == 5
    assert schedule["needs_rebuild"] is False


def test_api_create_prescription_legacy_end_payload(
    db_client: TestClient,
) -> None:
    payload = {
        "patient_id": "L100",
        "patient_name": "Старый С.С.",
        "start": "2026-03-03",
        "end": "2026-03-11",
        "interval_days": 2,
        "tolerance": 1,
    }
    response = db_client.post("/api/prescriptions", json=payload)
    assert response.status_code == 201
    created = response.json()
    assert created["injection_count"] == 5
    assert created["start_date"] == "2026-03-03"
    assert created["end_date"] == "2026-03-11"
    schedule = db_client.get("/api/schedule").json()
    assert len([i for i in schedule["injections"] if i["patient_id"] == "L100"]) == 5


@pytest.mark.parametrize(
    "changes",
    [
        {"start_date": "2026-13-40"},
        {"start_date": "не дата"},
        {"start_date": ""},
        {"injection_count": 0},
        {"injection_count": -1},
        {"injection_count": "5"},
        {"injection_count": True},
        {"interval_days": 0},
        {"interval_days": -2},
        {"interval_days": "2"},
        {"interval_days": True},
        {"tolerance": -1},
        {"tolerance": "1"},
        {"tolerance": 1.5},
        {"patient_id": ""},
        {"patient_name": "   "},
    ],
)
def test_api_create_prescription_validation(
    db_client: TestClient, changes: dict[str, object]
) -> None:
    response = db_client.post("/api/prescriptions", json=_prescription(**changes))
    assert response.status_code == 400
    assert "detail" in response.json()
    assert len(db_client.get("/api/prescriptions").json()) == 9


def test_api_create_prescription_bad_body(db_client: TestClient) -> None:
    missing = _prescription()
    del missing["start_date"]
    response = db_client.post("/api/prescriptions", json=missing)
    assert response.status_code == 400
    assert "start_date" in response.json()["detail"]

    missing_count = _prescription()
    del missing_count["injection_count"]
    response = db_client.post("/api/prescriptions", json=missing_count)
    assert response.status_code == 400
    assert "injection_count" in response.json()["detail"]

    response = db_client.post("/api/prescriptions", json=["не объект"])
    assert response.status_code == 400

    response = db_client.post(
        "/api/prescriptions",
        content=b"{not json",
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 400
    assert "JSON" in response.json()["detail"]


def test_api_delete_prescription(db_client: TestClient) -> None:
    created = db_client.post("/api/prescriptions", json=_prescription()).json()
    schedule = db_client.get("/api/schedule").json()
    injection = next(i for i in schedule["injections"] if i["patient_id"] == "P100")
    done = db_client.patch(
        f"/api/injections/{injection['id']}/status", json={"status": "done"}
    )
    assert done.status_code == 200

    response = db_client.delete(f"/api/prescriptions/{created['id']}")
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"

    items = {p["id"]: p for p in db_client.get("/api/prescriptions").json()}
    assert items[created["id"]]["status"] == "cancelled"

    schedule = db_client.get("/api/schedule").json()
    left = [i for i in schedule["injections"] if i["patient_id"] == "P100"]
    # Выполненный укол остаётся в истории, невыполненные удалены.
    assert len(left) == 1
    assert left[0]["id"] == injection["id"]
    assert left[0]["status"] == "done"
    assert schedule["metrics"]["done"] == 1
    assert schedule["metrics"]["pending"] == 82
    assert db_client.get("/api/settings").json()["needs_rebuild"] is True

    assert db_client.delete("/api/prescriptions/999999").status_code == 404
    # Повторная отмена уже отменённого назначения безопасна.
    assert db_client.delete(f"/api/prescriptions/{created['id']}").status_code == 200


def test_api_patch_injection_status(db_client: TestClient) -> None:
    schedule = db_client.get("/api/schedule").json()
    injection = schedule["injections"][0]
    original_date = injection["scheduled_date"]
    url = f"/api/injections/{injection['id']}/status"

    done = db_client.patch(url, json={"status": "done"})
    assert done.status_code == 200
    done_payload = done.json()
    assert done_payload["status"] == "done"
    assert done_payload["completed_at"]
    assert done_payload["scheduled_date"] == original_date

    schedule = db_client.get("/api/schedule").json()
    assert schedule["metrics"]["done"] == 1
    assert schedule["metrics"]["pending"] == 81

    repeat = db_client.patch(url, json={"status": "done"}).json()
    assert repeat["completed_at"] == done_payload["completed_at"]

    pending = db_client.patch(url, json={"status": "pending"}).json()
    assert pending["status"] == "pending"
    assert pending["completed_at"] is None

    cancelled = db_client.patch(url, json={"status": "cancelled"}).json()
    assert cancelled["status"] == "cancelled"
    schedule = db_client.get("/api/schedule").json()
    assert schedule["metrics"]["cancelled"] == 1
    assert schedule["metrics"]["pending"] == 81

    bad_status = db_client.patch(url, json={"status": "unknown"})
    assert bad_status.status_code == 400
    missing_status = db_client.patch(url, json={})
    assert missing_status.status_code == 400
    bad_body = db_client.patch(
        url, content=b"oops", headers={"Content-Type": "application/json"}
    )
    assert bad_body.status_code == 400
    assert db_client.patch(url, json=["done"]).status_code == 400
    assert (
        db_client.patch(
            "/api/injections/999999/status", json={"status": "done"}
        ).status_code
        == 404
    )


def test_api_patch_injection_of_cancelled_prescription(
    db_client: TestClient,
) -> None:
    created = db_client.post("/api/prescriptions", json=_prescription()).json()
    schedule = db_client.get("/api/schedule").json()
    injection = next(i for i in schedule["injections"] if i["patient_id"] == "P100")
    url = f"/api/injections/{injection['id']}/status"
    assert db_client.patch(url, json={"status": "done"}).status_code == 200
    assert db_client.delete(f"/api/prescriptions/{created['id']}").status_code == 200
    # Выполненный укол остался в истории, но назначение уже отменено.
    response = db_client.patch(url, json={"status": "pending"})
    assert response.status_code == 400
    assert "отменённого" in response.json()["detail"]


def test_api_today_and_patch_status_updates_counter(
    db_client: TestClient,
) -> None:
    today = date.today()
    payload = {
        "patient_id": "T100",
        "patient_name": "Сегодняшний С.С.",
        "start_date": today.isoformat(),
        "interval_days": 2,
        "injection_count": 5,
        "tolerance": 1,
    }
    created = db_client.post("/api/prescriptions", json=payload)
    assert created.status_code == 201
    assert created.json()["end_date"] == (today + timedelta(days=8)).isoformat()

    response = db_client.get("/api/today")
    assert response.status_code == 200
    today_data = response.json()
    assert set(today_data) >= {"date", "total", "done", "pending", "items"}
    assert today_data["date"] == today.isoformat()
    assert today_data["total"] == len(today_data["items"])
    assert today_data["total"] == today_data["done"] + today_data["pending"]
    assert today_data["items"], "новый укол должен быть виден на сегодня"
    target = next(i for i in today_data["items"] if i["patient_id"] == "T100")
    assert target["patient_name"] == "Сегодняшний С.С."
    assert target["status"] == "pending"
    assert target["scheduled_date"] == today.isoformat()
    assert target["interval_days"] == 2

    url = f"/api/injections/{target['id']}/status"
    done = db_client.patch(url, json={"status": "done"})
    assert done.status_code == 200
    after_done = db_client.get("/api/today").json()
    assert after_done["total"] == today_data["total"]
    assert after_done["done"] == today_data["done"] + 1
    assert after_done["pending"] == today_data["pending"] - 1
    done_item = next(i for i in after_done["items"] if i["id"] == target["id"])
    assert done_item["status"] == "done"

    schedule = db_client.get("/api/schedule").json()
    assert schedule["metrics"]["today_done"] == after_done["done"]
    assert schedule["metrics"]["today_pending"] == after_done["pending"]
    assert schedule["metrics"]["today_total"] == after_done["total"]

    pending = db_client.patch(url, json={"status": "pending"})
    assert pending.status_code == 200
    after_pending = db_client.get("/api/today").json()
    assert after_pending["done"] == today_data["done"]
    assert after_pending["pending"] == today_data["pending"]


def test_api_today_empty_after_all_prescriptions_cancelled(
    db_client: TestClient,
) -> None:
    for item in db_client.get("/api/prescriptions").json():
        assert db_client.delete(f"/api/prescriptions/{item['id']}").status_code == 200
    today_data = db_client.get("/api/today").json()
    assert today_data["total"] == 0
    assert today_data["done"] == 0
    assert today_data["pending"] == 0
    assert today_data["items"] == []


def test_api_schedule_on_date_filter(db_client: TestClient) -> None:
    today = date.today()
    created = db_client.post(
        "/api/prescriptions",
        json={
            "patient_id": "T200",
            "patient_name": "Датов Д.Д.",
            "start_date": today.isoformat(),
            "interval_days": 2,
            "injection_count": 2,
            "tolerance": 0,
        },
    )
    assert created.status_code == 201

    response = db_client.get("/api/schedule", params={"on_date": today.isoformat()})
    assert response.status_code == 200
    payload = response.json()
    assert payload["on_date"]["date"] == today.isoformat()
    assert payload["on_date"]["total"] == payload["today"]["total"]
    assert len(payload["days"]) == 1
    assert payload["days"][0]["date"] == today.isoformat()
    assert payload["injections"] == payload["on_date"]["items"]
    assert all(i["scheduled_date"] == today.isoformat() for i in payload["injections"])
    assert any(i["patient_id"] == "T200" for i in payload["injections"])

    # Можно запросить и конкретную дату демо-расписания.
    demo_day = db_client.get(
        "/api/schedule", params={"on_date": "2026-03-03"}
    ).json()
    assert demo_day["days"][0]["date"] == "2026-03-03"
    assert all(i["scheduled_date"] == "2026-03-03" for i in demo_day["injections"])

    bad = db_client.get("/api/schedule", params={"on_date": "03.03.2026"})
    assert bad.status_code == 400
    assert "on_date" in bad.json()["detail"]


def test_api_settings_guideline(db_client: TestClient) -> None:
    settings = db_client.get("/api/settings").json()
    assert settings["max_per_day"] == 8
    assert settings["needs_rebuild"] is False

    response = db_client.post("/api/settings", json={"max_per_day": 3})
    assert response.status_code == 200
    assert response.json()["max_per_day"] == 3
    # Ориентир не требует пересчёта: расписание не меняется.
    assert response.json()["needs_rebuild"] is False
    assert db_client.get("/api/settings").json()["max_per_day"] == 3

    assert db_client.post("/api/settings", json={"max_per_day": 0}).status_code == 400
    assert db_client.post("/api/settings", json={"max_per_day": "8"}).status_code == 400
    assert db_client.post("/api/settings", json={"max_per_day": True}).status_code == 400
    assert db_client.post("/api/settings", json={}).status_code == 400
    assert db_client.post("/api/settings", json=[3]).status_code == 400
    bad_json = db_client.post(
        "/api/settings",
        content=b"oops",
        headers={"Content-Type": "application/json"},
    )
    assert bad_json.status_code == 400

    rebuilt = db_client.post(
        "/api/schedule/rebuild", params={"algorithm": "greedy", "max_per_day": 3}
    )
    assert rebuilt.status_code == 200
    payload = rebuilt.json()
    assert payload["max_per_day"] == 3
    assert payload["metrics"]["total_injections"] == 82
    # Лимит 3 — только ориентир: уколы не блокируются, максимум может быть больше.
    assert payload["metrics"]["max_load"] > 3
    assert any(d["high_load"] for d in payload["days"])
    assert all(i["conflict"] is False for i in payload["injections"])


def test_rebuild_greedy_keeps_done_fixed(db_client: TestClient) -> None:
    created = db_client.post(
        "/api/prescriptions",
        json=_prescription(
            patient_id="P200",
            patient_name="Новый Н.Н.",
            start_date="2026-03-03",
            interval_days=1,
            injection_count=7,
            tolerance=1,
        ),
    ).json()
    assert created["status"] == "active"
    schedule = db_client.get("/api/schedule").json()
    new_injections = [i for i in schedule["injections"] if i["patient_id"] == "P200"]
    assert len(new_injections) == 7
    done_injection = new_injections[0]
    done_date = done_injection["scheduled_date"]
    done_response = db_client.patch(
        f"/api/injections/{done_injection['id']}/status", json={"status": "done"}
    )
    assert done_response.status_code == 200

    response = db_client.post(
        "/api/schedule/rebuild", params={"algorithm": "greedy"}
    )
    assert response.status_code == 200
    rebuilt = response.json()
    assert rebuilt["algorithm"] == "greedy"
    assert rebuilt["needs_rebuild"] is False
    assert rebuilt["metrics"]["done"] == 1
    assert rebuilt["metrics"]["pending"] == 88
    assert rebuilt["metrics"]["total_injections"] == 89
    assert rebuilt["metrics"]["max_load"] <= 8

    by_id = {i["id"]: i for i in rebuilt["injections"]}
    assert by_id[done_injection["id"]]["status"] == "done"
    assert by_id[done_injection["id"]]["scheduled_date"] == done_date
    day_cell = next(d for d in rebuilt["days"] if d["date"] == done_date)
    assert any(i["id"] == done_injection["id"] for i in day_cell["injections"])

    pending_new = [
        i
        for i in rebuilt["injections"]
        if i["patient_id"] == "P200" and i["status"] == "pending"
    ]
    assert len(pending_new) == 6
    for item in pending_new:
        assert abs(
            (date.fromisoformat(item["scheduled_date"]) - date.fromisoformat(item["ideal_date"])).days
        ) <= 1


def test_rebuild_exact_on_demo(db_client: TestClient) -> None:
    response = db_client.post("/api/schedule/rebuild?algorithm=exact")
    assert response.status_code == 200
    payload = response.json()
    assert payload["algorithm"] == "exact"
    assert payload["metrics"]["total_injections"] == 82
    assert payload["metrics"]["max_load"] <= 6
    assert payload["needs_rebuild"] is False


def test_rebuild_exact_keeps_done_fixed(db_client: TestClient) -> None:
    for item in db_client.get("/api/prescriptions").json():
        assert db_client.delete(f"/api/prescriptions/{item['id']}").status_code == 200
    assert db_client.get("/api/schedule").json()["days"] == []

    for patient_id, name in (("A1", "Альфа А.А."), ("B1", "Бета Б.Б.")):
        created = db_client.post(
            "/api/prescriptions",
            json=_prescription(
                patient_id=patient_id,
                patient_name=name,
                start_date="2026-04-01",
                interval_days=1,
                injection_count=5,
                tolerance=1,
            ),
        )
        assert created.status_code == 201

    schedule = db_client.get("/api/schedule").json()
    assert schedule["metrics"]["total_injections"] == 10
    target = next(
        i
        for i in schedule["injections"]
        if i["patient_id"] == "A1" and i["ideal_date"] == "2026-04-03"
    )
    fixed_date = target["scheduled_date"]
    done = db_client.patch(
        f"/api/injections/{target['id']}/status", json={"status": "done"}
    )
    assert done.status_code == 200

    response = db_client.post("/api/schedule/rebuild", params={"algorithm": "exact"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["algorithm"] == "exact"
    assert payload["needs_rebuild"] is False
    assert payload["metrics"]["done"] == 1
    assert payload["metrics"]["pending"] == 9
    assert payload["metrics"]["max_load"] <= 3
    fixed = {i["id"]: i for i in payload["injections"]}[target["id"]]
    assert fixed["status"] == "done"
    assert fixed["scheduled_date"] == fixed_date


def test_rebuild_exact_ignores_low_guideline(db_client: TestClient) -> None:
    response = db_client.post(
        "/api/schedule/rebuild",
        params={"algorithm": "exact", "max_per_day": 1, "time_limit": 0.1},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["algorithm"] == "exact"
    assert payload["max_per_day"] == 1
    assert payload["metrics"]["total_injections"] == 82
    assert payload["metrics"]["max_load"] > 1
    assert len(payload["injections"]) == 82
    assert any(d["high_load"] for d in payload["days"])
    assert "overloaded_days" not in payload["metrics"]
    assert "conflicts" not in payload["metrics"]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"params": {"algorithm": "magic"}},
        {"params": {"algorithm": ""}},
        {"params": {"max_per_day": "abc"}},
        {"params": {"max_per_day": "3.5"}},
        {"params": {"time_limit": "abc"}},
        {"json": {"algorithm": 5}},
        {"json": {"max_per_day": "8"}},
        {"json": {"time_limit": -1}},
    ],
)
def test_rebuild_invalid_params(
    db_client: TestClient, kwargs: dict[str, object]
) -> None:
    response = db_client.post("/api/schedule/rebuild", **kwargs)  # type: ignore[arg-type]
    assert response.status_code == 400
    assert "detail" in response.json()


def test_rebuild_bad_body(db_client: TestClient) -> None:
    bad_json = db_client.post(
        "/api/schedule/rebuild",
        content=b"oops",
        headers={"Content-Type": "application/json"},
    )
    assert bad_json.status_code == 400
    list_body = db_client.post("/api/schedule/rebuild", json=["greedy"])
    assert list_body.status_code == 400


def test_rebuild_body_params_and_cancelled_injection(
    db_client: TestClient,
) -> None:
    created = db_client.post(
        "/api/prescriptions",
        json=_prescription(
            patient_id="P300",
            patient_name="Отмена О.О.",
            start_date="2026-03-10",
            interval_days=1,
            injection_count=3,
            tolerance=1,
        ),
    ).json()
    assert created["status"] == "active"
    schedule = db_client.get("/api/schedule").json()
    target = next(
        i
        for i in schedule["injections"]
        if i["patient_id"] == "P300" and i["ideal_date"] == "2026-03-11"
    )
    cancelled = db_client.patch(
        f"/api/injections/{target['id']}/status", json={"status": "cancelled"}
    )
    assert cancelled.status_code == 200

    response = db_client.post(
        "/api/schedule/rebuild", json={"algorithm": "greedy", "max_per_day": 7}
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["algorithm"] == "greedy"
    assert payload["max_per_day"] == 7
    assert payload["metrics"]["total_injections"] == 84
    assert payload["metrics"]["cancelled"] == 1
    assert payload["metrics"]["pending"] == 84
    by_id = {i["id"]: i for i in payload["injections"]}
    assert by_id[target["id"]]["status"] == "cancelled"
    assert by_id[target["id"]]["scheduled_date"] == target["scheduled_date"]
    p300 = [i for i in payload["injections"] if i["patient_id"] == "P300"]
    assert len(p300) == 3

    # Query-параметр имеет приоритет над JSON-телом.
    override = db_client.post(
        "/api/schedule/rebuild?algorithm=GREEDY&max_per_day=8",
        json={"algorithm": "exact", "max_per_day": 2},
    )
    assert override.status_code == 200
    assert override.json()["algorithm"] == "greedy"
    assert override.json()["max_per_day"] == 8


def test_open_db_migrates_old_schema_and_seeds_demo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "data" / "app.db"
    db_path.parent.mkdir(parents=True)
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE prescriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id TEXT NOT NULL,
            patient_name TEXT NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            interval_days INTEGER NOT NULL,
            tolerance INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'active'
        );
        CREATE TABLE settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        INSERT INTO prescriptions
            (patient_id, patient_name, start_date, end_date, interval_days, tolerance, status)
        VALUES ('OLD1', 'Старый П.П.', '2026-03-01', '2026-03-10', 2, 1, 'active');
        """
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(app_module, "DB_PATH", db_path)
    with TestClient(app) as client:
        items = client.get("/api/prescriptions").json()
        assert len(items) == 9
        assert all("injection_count" in item for item in items)
        assert all("start_date" in item for item in items)
        assert all(item["patient_id"] != "OLD1" for item in items)
        schedule = client.get("/api/schedule").json()
        assert schedule["metrics"]["total_injections"] == 82
        assert schedule["needs_rebuild"] is False
