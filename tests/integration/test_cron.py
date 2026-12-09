"""定时任务恢复、执行投递、重叠和超时。"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator, Sequence
from datetime import datetime
from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from waimaoban.cli import main
from waimaoban.cron import CronService
from waimaoban.cron.parse import SHANGHAI
from waimaoban.llm import FakeProvider, LLMMessage, StreamEvent, ToolSpec, Usage
from waimaoban.server import create_app


def _init(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(tmp_path))
    result = CliRunner().invoke(
        main,
        ["init", "--username", "admin", "--password", "Admin1234"],
    )
    assert result.exit_code == 0, result.output


def _login(client: TestClient) -> None:
    response = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "Admin1234", "profile": "trade"},
    )
    assert response.status_code == 200, response.text
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"


def _expert(client: TestClient) -> str:
    model = client.post(
        "/api/models",
        json={
            "provider": "ollama",
            "model_name": "fake-model",
            "base_url": "http://127.0.0.1:1",
        },
    )
    assert model.status_code == 200, model.text
    expert = client.post(
        "/api/experts",
        json={"name": "待办助手", "persona": "general", "model_id": model.json()["id"]},
    )
    assert expert.status_code == 200, expert.text
    return str(expert.json()["id"])


def _job(client: TestClient, expert_id: str, name: str) -> str:
    created = client.post(
        "/api/cron",
        json={
            "expert_id": expert_id,
            "expr": "0 8 * * *",
            "prompt": f"汇总{name}",
            "name": name,
        },
    )
    assert created.status_code == 200, created.text
    return str(created.json()["id"])


def _wait_note(client: TestClient, text: str) -> dict[str, object]:
    last = ""
    for _ in range(80):
        response = client.get("/api/notifications")
        assert response.status_code == 200, response.text
        last = response.text
        notes = response.json()["notifications"]
        assert isinstance(notes, list)
        for item in notes:
            if isinstance(item, dict) and text in f"{item.get('title', '')}{item.get('body', '')}":
                return item
        time.sleep(0.05)
    raise AssertionError(last)


class _Hold(FakeProvider):
    def __init__(self) -> None:
        super().__init__([StreamEvent.token("今天有三件待办"), StreamEvent.done(Usage())])
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def stream(
        self,
        messages: Sequence[LLMMessage],
        tools: Sequence[ToolSpec],
        model: str,
        *,
        max_tokens: int | None = None,
    ) -> AsyncIterator[StreamEvent]:
        _ = messages, tools, model, max_tokens
        self.started.set()
        await self.release.wait()
        for event in self._script:
            yield event


class _Slow(FakeProvider):
    def __init__(self) -> None:
        super().__init__([StreamEvent.token("晚了"), StreamEvent.done(Usage())])

    async def stream(
        self,
        messages: Sequence[LLMMessage],
        tools: Sequence[ToolSpec],
        model: str,
        *,
        max_tokens: int | None = None,
    ) -> AsyncIterator[StreamEvent]:
        _ = messages, tools, model, max_tokens
        await asyncio.sleep(30)
        for event in self._script:
            yield event


def test_restart_restores_jobs_with_fake_clock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    frozen = datetime(2026, 1, 1, 7, 0, tzinfo=SHANGHAI)
    with TestClient(create_app()) as client:
        _login(client)
        expert_id = _expert(client)
        for name in ("甲", "乙", "丙"):
            _job(client, expert_id, name)

        async def _restart() -> None:
            old = client.app.state.cron
            await old.shutdown()
            fresh = CronService(
                client.app.state.db,
                client.app.state.settings,
                client.app.state.processor,
                client.app.state.llm_runner,
                clock=lambda: frozen,
            )
            await fresh.startup()
            client.app.state.cron = fresh

        client.portal.call(_restart)
        listed = client.get("/api/cron")
        assert listed.status_code == 200, listed.text
        jobs = listed.json()["jobs"]
        assert isinstance(jobs, list)
        assert len(jobs) == 3
        assert {item["name"] for item in jobs} == {"甲", "乙", "丙"}
        assert all(str(item["next_run"]).startswith("2026-01-01T08:00:00") for item in jobs)


def test_run_now_delivers_a_web_notification(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    reply = [StreamEvent.token("今天有三件待办"), StreamEvent.done(Usage())]
    empty = [StreamEvent.token("[]"), StreamEvent.done(Usage())]
    fake = FakeProvider(reply)
    fake.enqueue([reply, empty])
    with TestClient(create_app()) as client:
        _login(client)
        client.app.state.llm_runner.use_provider("ollama", fake)
        expert_id = _expert(client)
        job_id = _job(client, expert_id, "早报")
        started = client.post(f"/api/cron/{job_id}/run_now")
        assert started.status_code == 200, started.text
        note = _wait_note(client, "今天有三件待办")
        assert note["level"] == "info"


def test_overlap_skips_the_second_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    hold = _Hold()
    with TestClient(create_app()) as client:
        _login(client)
        client.app.state.llm_runner.use_provider("ollama", hold)
        expert_id = _expert(client)
        job_id = _job(client, expert_id, "慢任务")
        first = client.post(f"/api/cron/{job_id}/run_now")
        assert first.status_code == 200, first.text
        deadline = time.monotonic() + 5
        while not hold.started.is_set() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert hold.started.is_set()
        second = client.post(f"/api/cron/{job_id}/run_now")
        assert second.status_code == 200, second.text
        skipped = _wait_note(client, "上一次还在执行，本次已跳过")
        assert skipped["level"] == "error"
        hold.release.set()
        done = _wait_note(client, "今天有三件待办")
        assert done["level"] == "info"


@pytest.mark.slow
def test_timeout_notifies_in_chinese(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    monkeypatch.setattr("waimaoban.cron.scheduler.RUN_TIMEOUT_SECONDS", 0.05)
    with TestClient(create_app()) as client:
        _login(client)
        client.app.state.llm_runner.use_provider("ollama", _Slow())
        expert_id = _expert(client)
        job_id = _job(client, expert_id, "超时任务")
        started = client.post(f"/api/cron/{job_id}/run_now")
        assert started.status_code == 200, started.text
        note = _wait_note(client, "定时任务执行超过 5 分钟，已终止")
        assert note["level"] == "error"
        listed = client.get("/api/cron")
        matched = next(item for item in listed.json()["jobs"] if item["id"] == job_id)
        assert "5 分钟" in str(matched["last_error"])


def test_natural_language_waits_for_confirmation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    payload = json.dumps(
        {
            "expr": "0 8 * * *",
            "name": "今日待办",
            "prompt": "发今日待办",
            "explanation": "每天早上 8 点执行",
        },
        ensure_ascii=False,
    )
    fake = FakeProvider([StreamEvent.token(payload), StreamEvent.done(Usage())])
    with TestClient(create_app()) as client:
        _login(client)
        client.app.state.llm_runner.use_provider("ollama", fake)
        expert_id = _expert(client)
        preview = client.post(
            "/api/cron",
            json={"natural": "每天早上8点发今日待办", "expert_id": expert_id},
        )
        assert preview.status_code == 200, preview.text
        body = preview.json()
        assert body["confirmed"] is False
        assert body["expr"] == "0 8 * * *"
        assert body["explanation"] == "每天早上 8 点执行"
        assert client.get("/api/cron").json()["jobs"] == []
        created = client.post(
            "/api/cron",
            json={
                "expert_id": expert_id,
                "expr": body["expr"],
                "prompt": body["prompt"],
                "name": body["name"],
            },
        )
        assert created.status_code == 200, created.text
        assert created.json()["name"] == "今日待办"
        assert len(client.get("/api/cron").json()["jobs"]) == 1
