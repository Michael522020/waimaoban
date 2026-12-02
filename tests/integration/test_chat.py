"""专家对话、崩溃恢复与记忆召回。"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from waimaoban.agent.extract import extract_and_store
from waimaoban.cli import main
from waimaoban.db import MemoryRecord, MessageRecord, insert_memory, insert_message
from waimaoban.llm import FakeProvider, StreamEvent, ToolCall, Usage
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
    token = response.json()["access_token"]
    assert isinstance(token, str)
    client.headers["Authorization"] = f"Bearer {token}"


@contextmanager
def _client() -> Iterator[TestClient]:
    with TestClient(create_app()) as client:
        _login(client)
        yield client


def _model(client: TestClient) -> str:
    response = client.post(
        "/api/models",
        json={
            "provider": "ollama",
            "model_name": "fake-model",
            "base_url": "http://127.0.0.1:11434",
        },
    )
    assert response.status_code == 200, response.text
    model_id = response.json()["id"]
    assert isinstance(model_id, str)
    return model_id


def _expert(client: TestClient, model_id: str, **extra: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "name": "周报助手",
        "persona": "weekly",
        "model_id": model_id,
    }
    payload.update(extra)
    response = client.post("/api/experts", json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert isinstance(body, dict)
    return body


def _session(client: TestClient, expert_id: str, title: str = "新会话") -> str:
    response = client.post(
        "/api/sessions",
        json={"expert_id": expert_id, "title": title},
    )
    assert response.status_code == 200, response.text
    session_id = response.json()["id"]
    assert isinstance(session_id, str)
    return session_id


def _parse_sse(payload: str) -> list[tuple[str, dict[str, object]]]:
    events: list[tuple[str, dict[str, object]]] = []
    name = ""
    data: list[str] = []
    for line in payload.splitlines():
        if line.startswith("event:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data.append(line.split(":", 1)[1].strip())
        elif line == "" and name:
            parsed = json.loads("".join(data))
            assert isinstance(parsed, dict)
            events.append((name, parsed))
            name = ""
            data = []
    return events


def _chat(client: TestClient, session_id: str, content: str) -> list[tuple[str, dict[str, object]]]:
    with client.stream(
        "POST",
        f"/api/sessions/{session_id}/chat",
        json={"content": content},
    ) as response:
        raw = response.read().decode("utf-8")
        assert response.status_code == 200, raw
    return _parse_sse(raw)


def _drain(client: TestClient) -> None:
    async def _wait() -> None:
        await client.app.state.processor.drain()

    client.portal.call(_wait)


def test_chat_persists_messages_and_sse(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    script = [
        StreamEvent.token("本周完成了报关"),
        StreamEvent.done(Usage(4, 6)),
    ]
    fake = FakeProvider(script)
    fake.enqueue([script, [StreamEvent.token("[]"), StreamEvent.done(Usage(1, 1))]])
    with _client() as client:
        client.app.state.llm_runner.use_provider("ollama", fake)
        model_id = _model(client)
        expert = _expert(client, model_id, mbti="INTJ")
        expert_id = str(expert["id"])
        soul = Path(str(expert["workspace_path"])) / "SOUL.md"
        assert "周报秘书" in soul.read_text(encoding="utf-8")
        assert "INTJ" in soul.read_text(encoding="utf-8")
        session_id = _session(client, expert_id, "第一周")
        events = _chat(client, session_id, "帮我写周报")
        assert [name for name, _event in events] == ["token", "done"]
        assert events[0][1]["delta"] == "本周完成了报关"
        assert events[1][1]["usage"] == {"input_tokens": 4, "output_tokens": 6}
        history = client.get(f"/api/sessions/{session_id}/messages")
        assert history.status_code == 200
        messages = history.json()["messages"]
        assert [item["content"] for item in messages] == ["帮我写周报", "本周完成了报关"]
        assert messages[1]["status"] == "done"
        _drain(client)


def test_memory_tool_runs_inside_chat(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    fake = FakeProvider([StreamEvent.token("[]"), StreamEvent.done(Usage())])
    fake.enqueue(
        [
            [
                StreamEvent.with_tool_calls(
                    [
                        ToolCall(
                            name="memory_write",
                            args={"content": "客户偏好海运整箱", "kind": "preference"},
                            call_id="c1",
                        )
                    ]
                ),
                StreamEvent.done(Usage(1, 1)),
            ],
            [StreamEvent.token("已经记下了"), StreamEvent.done(Usage(1, 1))],
            [StreamEvent.token("[]"), StreamEvent.done(Usage())],
        ]
    )
    with _client() as client:
        client.app.state.llm_runner.use_provider("ollama", fake)
        model_id = _model(client)
        expert = _expert(client, model_id)
        expert_id = str(expert["id"])
        session_id = _session(client, expert_id)
        events = _chat(client, session_id, "记一下")
        names = [name for name, _event in events]
        assert names[0] == "tool_call"
        assert "token" in names
        assert names[-1] == "done"
        assert events[0][1]["name"] == "memory_write"
        assert events[0][1]["call_id"] == "c1"
        assert any(item[1].get("delta") == "已经记下了" for item in events if item[0] == "token")
        listed = client.get(f"/api/experts/{expert_id}/memories")
        assert listed.json()["total"] == 1
        assert listed.json()["memories"][0]["content"] == "客户偏好海运整箱"
        history = client.get(f"/api/sessions/{session_id}/messages")
        assistant = history.json()["messages"][1]
        assert assistant["tool_calls"][0]["name"] == "memory_write"
        assert assistant["status"] == "done"
        _drain(client)


def test_disabled_expert_rejects_chat_and_delete_needs_confirm(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    with _client() as client:
        model_id = _model(client)
        expert_id = str(_expert(client, model_id)["id"])
        session_id = _session(client, expert_id)
        denied = client.delete(f"/api/experts/{expert_id}")
        assert denied.status_code == 400
        assert denied.json()["message"] == "删除专家需要确认"
        disabled = client.patch(f"/api/experts/{expert_id}", json={"status": "disabled"})
        assert disabled.status_code == 200
        chat = client.post(f"/api/sessions/{session_id}/chat", json={"content": "在吗"})
        assert chat.status_code == 400
        assert chat.json()["message"] == "该专家已停用"
        removed = client.delete(f"/api/experts/{expert_id}", params={"confirm": "true"})
        assert removed.status_code == 200
        missing = client.get(f"/api/experts/{expert_id}")
        assert missing.status_code == 404
        listed = client.get("/api/experts")
        assert listed.json()["experts"] == []


def test_restart_marks_interrupted_message(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    with _client() as client:
        model_id = _model(client)
        expert_id = str(_expert(client, model_id)["id"])
        session_id = _session(client, expert_id)

        async def _plant() -> None:
            async with client.app.state.db.acquire() as connection:
                await insert_message(
                    connection,
                    MessageRecord(
                        id="interrupted",
                        session_id=session_id,
                        role="assistant",
                        content="",
                        tool_calls=[],
                        refs=[],
                        status="llm_streaming",
                        usage={},
                        created_at="2024-01-01T00:00:00+00:00",
                    ),
                )
                await insert_message(
                    connection,
                    MessageRecord(
                        id="finished",
                        session_id=session_id,
                        role="assistant",
                        content="已经完成",
                        tool_calls=[],
                        refs=[],
                        status="done",
                        usage={},
                        created_at="2024-01-02T00:00:00+00:00",
                    ),
                )

        client.portal.call(_plant)

    fake = FakeProvider(
        [StreamEvent.token("重启后仍可回复"), StreamEvent.done(Usage(1, 1))]
    )
    with _client() as client:
        assert client.app.state.processor.has_expert(expert_id)
        history = client.get(f"/api/sessions/{session_id}/messages").json()["messages"]
        by_id = {item["id"]: item for item in history}
        assert by_id["interrupted"]["status"] == "failed"
        assert by_id["interrupted"]["content"] == "服务重启中断"
        assert by_id["finished"]["status"] == "done"
        assert by_id["finished"]["content"] == "已经完成"
        client.app.state.llm_runner.use_provider("ollama", fake)
        events = _chat(client, session_id, "还在吗")
        assert events[0][1]["delta"] == "重启后仍可回复"


def test_search_export_and_recency(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    with _client() as client:
        model_id = _model(client)
        expert_id = str(_expert(client, model_id)["id"])

        async def _seed() -> None:
            database = client.app.state.db
            async with database.acquire() as connection:
                await insert_memory(
                    connection,
                    MemoryRecord(
                        id="old-memory",
                        expert_id=expert_id,
                        content="客户偏好海运整箱",
                        kind="preference",
                        created_at="2020-01-01T00:00:00+00:00",
                    ),
                )
                await insert_memory(
                    connection,
                    MemoryRecord(
                        id="new-memory",
                        expert_id=expert_id,
                        content="客户偏好海运整箱",
                        kind="preference",
                        created_at="2026-01-01T00:00:00+00:00",
                    ),
                )
            service = client.app.state.processor.memory_service(expert_id)
            hits = await service.search("海运整箱怎么安排", top_k=2)
            assert [item.id for item in hits] == ["new-memory", "old-memory"]
            short = await service.search("海运", top_k=5)
            assert {item.id for item in short} == {"new-memory", "old-memory"}

        client.portal.call(_seed)
        exported = client.get(f"/api/experts/{expert_id}/memories/export")
        assert exported.status_code == 200
        assert "客户偏好海运整箱" in exported.text
        path = Path(str(_expert_path(client, expert_id))) / "memory.jsonl"
        assert path.is_file()
        removed = client.delete(f"/api/experts/{expert_id}/memories/old-memory")
        assert removed.status_code == 200
        listed = client.get(f"/api/experts/{expert_id}/memories")
        assert listed.json()["total"] == 1


def _expert_path(client: TestClient, expert_id: str) -> str:
    response = client.get(f"/api/experts/{expert_id}")
    assert response.status_code == 200
    workspace = response.json()["workspace_path"]
    assert isinstance(workspace, str)
    return workspace


def test_extract_then_recall_in_new_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    extract = '[{"content":"客户偏好海运整箱","kind":"preference"}]'
    fake = FakeProvider([StreamEvent.token("[]"), StreamEvent.done(Usage())])
    fake.enqueue(
        [
            [StreamEvent.token("好的，我记下了"), StreamEvent.done(Usage(1, 1))],
            [StreamEvent.token(extract), StreamEvent.done(Usage(1, 1))],
            [StreamEvent.token("按你的偏好，客户偏好海运整箱"), StreamEvent.done(Usage(2, 2))],
        ]
    )
    with _client() as client:
        client.app.state.llm_runner.use_provider("ollama", fake)
        model_id = _model(client)
        expert_id = str(_expert(client, model_id)["id"])
        first = _session(client, expert_id, "会话A")
        _chat(client, first, "请记住：客户偏好海运整箱")
        _drain(client)
        listed = client.get(f"/api/experts/{expert_id}/memories")
        assert listed.json()["memories"][0]["content"] == "客户偏好海运整箱"
        second = _session(client, expert_id, "会话B")
        events = _chat(client, second, "海运整箱怎么安排")
        assert events[-1][0] == "done"
        matched = [
            call
            for call in fake.calls
            if any(
                item.role == "user" and item.content == "海运整箱怎么安排"
                for item in call.messages
            )
        ]
        assert matched
        system = next(item.content for item in matched[0].messages if item.role == "system")
        assert "长期记忆" in system
        assert "客户偏好海运整箱" in system
        history = client.get(f"/api/sessions/{second}/messages").json()["messages"]
        assert history[-1]["content"] == "按你的偏好，客户偏好海运整箱"


def test_extract_retries_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _init(tmp_path, monkeypatch)
    fake = FakeProvider([StreamEvent.token("[]"), StreamEvent.done(Usage())])
    fake.enqueue(
        [
            [StreamEvent.token("不是json"), StreamEvent.done(Usage())],
            [
                StreamEvent.token('[{"content":"客户偏好海运整箱","kind":"fact"}]'),
                StreamEvent.done(Usage()),
            ],
        ]
    )
    with _client() as client:
        runner = client.app.state.llm_runner
        runner.use_provider("ollama", fake)
        model_id = _model(client)
        expert_id = str(_expert(client, model_id)["id"])

        async def _run() -> None:
            service = client.app.state.processor.memory_service(expert_id)
            await extract_and_store(runner, service, model_id, "请记住", "好的")

        with caplog.at_level(logging.WARNING):
            client.portal.call(_run)
        listed = client.get(f"/api/experts/{expert_id}/memories")
        assert listed.json()["memories"][0]["kind"] == "fact"
    assert len(fake.calls) == 2
    assert "将静默重试一次" in caplog.text
