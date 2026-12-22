"""Тесты веб-обёртки FastAPI (app.py)."""

from __future__ import annotations

import json
import subprocess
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


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_calendar(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Расписание уколов" in response.text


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
        "conflicts",
    ):
        assert key in payload
    assert payload["total_injections"] == 82
    assert payload["max_load"] == 6
    assert payload["conflicts"] == 0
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

    response = client.get("/")
    assert response.status_code == 500
    assert "text/html" in response.headers["content-type"]
    assert "завершилась с кодом 1" in response.text
    assert "CLI упал специально для теста" in response.text

    metrics_response = client.get("/metrics")
    assert metrics_response.status_code == 500
    assert "error" in metrics_response.json()
    assert "завершилась с кодом 1" in metrics_response.json()["error"]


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
