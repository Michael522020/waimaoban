"""登记本地 stdio MCP 服务，并在对话里调用它的工具。"""

from __future__ import annotations

import asyncio
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from waimaoban.cli import main
from waimaoban.llm import FakeProvider, StreamEvent, ToolCall, Usage
from waimaoban.mcp.client import DiscoveredTool
from waimaoban.server import create_app
from waimaoban.tools import ToolContext

ROOT = Path(__file__).resolve().parents[2]
_ECHO = ROOT / "examples" / "mcp" / "echo_server.py"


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


def _expert(client: TestClient) -> tuple[str, str]:
    model = client.post(
        "/api/models",
        json={"provider": "ollama", "model_name": "fake-model", "base_url": "http://127.0.0.1:1"},
    )
    assert model.status_code == 200, model.text
    expert = client.post(
        "/api/experts",
        json={"name": "MCP 助手", "persona": "general", "model_id": model.json()["id"]},
    )
    assert expert.status_code == 200, expert.text
    expert_id = str(expert.json()["id"])
    session = client.post("/api/sessions", json={"expert_id": expert_id, "title": "MCP"})
    assert session.status_code == 200, session.text
    return expert_id, str(session.json()["id"])


def _join(client: TestClient) -> None:
    async def _wait() -> None:
        tasks = list(client.app.state.mcp._tasks)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    client.portal.call(_wait)


def _server(client: TestClient, server_id: str) -> dict[str, object]:
    response = client.get("/api/mcp")
    assert response.status_code == 200, response.text
    rows = response.json()["servers"]
    assert isinstance(rows, list)
    for item in rows:
        if isinstance(item, dict) and item.get("id") == server_id:
            return item
    raise AssertionError(server_id)


def _wait_status(client: TestClient, server_id: str, status: str) -> dict[str, object]:
    item: dict[str, object] = {}
    for _ in range(40):
        _join(client)
        item = _server(client, server_id)
        if item.get("status") == status:
            return item
        time.sleep(0.05)
    raise AssertionError(item)


def _sse(payload: str) -> list[tuple[str, dict[str, object]]]:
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
    return _sse(raw)


def _tool_script(name: str) -> list[StreamEvent]:
    return [
        StreamEvent.with_tool_calls(
            [ToolCall(name=name, args={"text": "上海"}, call_id="call-1")]
        ),
        StreamEvent.done(Usage(1, 1)),
    ]


def _reply(text: str) -> list[StreamEvent]:
    return [StreamEvent.token(text), StreamEvent.done(Usage())]


@pytest.mark.slow
def test_stdio_tool_is_called_from_chat_and_reconnects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    fake = FakeProvider([StreamEvent.token("[]"), StreamEvent.done(Usage())])
    with TestClient(create_app()) as client:
        _login(client)
        client.app.state.llm_runner.use_provider("ollama", fake)
        expert_id, session_id = _expert(client)
        created = client.post(
            "/api/mcp",
            json={
                "name": "回显",
                "transport": "stdio",
                "command": sys.executable,
                "args": [str(_ECHO)],
                "expert_ids": [expert_id],
            },
        )
        assert created.status_code == 200, created.text
        server_id = str(created.json()["id"])
        ready = _wait_status(client, server_id, "connected")
        tools = ready["tools"]
        assert isinstance(tools, list) and tools
        public_name = str(tools[0]["public_name"])
        assert tools[0]["name"] == "echo"
        empty = [StreamEvent.token("[]"), StreamEvent.done(Usage())]
        echo = _reply("已收到：上海")
        fake.enqueue(
            [
                _tool_script(public_name),
                echo,
                empty,
                _tool_script(public_name),
                echo,
                empty,
            ]
        )
        events = _chat(client, session_id, "帮我回显上海")
        assert any(event.get("delta") == "已收到：上海" for _name, event in events)
        assert any(
            name == "tool_call" and event.get("name") == public_name for name, event in events
        )
        audits = client.get("/api/audit", params={"tool": public_name})
        assert audits.status_code == 200, audits.text
        assert any("已收到：上海" in str(item["result"]) for item in audits.json()["entries"])

        async def _drop() -> None:
            await client.app.state.mcp.drop(server_id)

        client.portal.call(_drop)
        assert _server(client, server_id)["status"] == "reconnecting"
        again = _chat(client, session_id, "再回显一次")
        assert any(event.get("delta") == "已收到：上海" for _name, event in again)
        assert any(
            name == "tool_call" and event.get("name") == public_name for name, event in again
        )
        audits = client.get("/api/audit", params={"tool": public_name})
        results = [str(item["result"]) for item in audits.json()["entries"]]
        assert results.count("已收到：上海") >= 2


@pytest.mark.slow
def test_unreachable_server_does_not_break_chat(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    fake = FakeProvider([StreamEvent.token("[]"), StreamEvent.done(Usage())])
    fake.enqueue(
        [
            [StreamEvent.token("今天没有调用工具"), StreamEvent.done(Usage(1, 1))],
            [StreamEvent.token("[]"), StreamEvent.done(Usage())],
        ]
    )
    with TestClient(create_app()) as client:
        _login(client)
        client.app.state.llm_runner.use_provider("ollama", fake)
        _expert_id, session_id = _expert(client)
        created = client.post(
            "/api/mcp",
            json={
                "name": "不存在的服务",
                "transport": "stdio",
                "command": "waimaoban-missing-mcp",
                "args": [],
                "expert_ids": [_expert_id],
            },
        )
        assert created.status_code == 200, created.text
        server_id = str(created.json()["id"])
        item = _wait_status(client, server_id, "reconnecting")
        assert item["tools"] == []
        assert "连不上" in str(item["last_error"])
        events = _chat(client, session_id, "你好")
        assert any(event.get("delta") == "今天没有调用工具" for _name, event in events)


def _immediate(count: int) -> float | None:
    return None if count >= 10 else 0


def test_ten_failures_disable_the_server(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)

    async def _boom(_record: object, _credential: str) -> object:
        raise OSError("missing")

    monkeypatch.setattr("waimaoban.mcp.registry.retry_delay", _immediate)
    with TestClient(create_app()) as client:
        _login(client)
        client.app.state.mcp._opener = _boom
        created = client.post(
            "/api/mcp",
            json={"name": "总会失败", "transport": "stdio", "command": "nope"},
        )
        assert created.status_code == 200, created.text
        server_id = str(created.json()["id"])
        item = _wait_status(client, server_id, "disabled")
        assert item["last_error"] == "MCP 服务连续连接失败，已停用"
        assert item["enabled"] is False


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _echo_tool() -> DiscoveredTool:
    return DiscoveredTool(
        name="echo",
        description="回显一段文字",
        parameters={"type": "object", "properties": {"text": {"type": "string"}}},
    )


@pytest.mark.slow
def test_http_tool_is_discovered_and_called(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    port = _free_port()
    process = subprocess.Popen(
        [sys.executable, str(_ECHO), "http", str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise AssertionError(f"HTTP MCP 已退出：{process.returncode}")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                break
        except OSError:
            time.sleep(0.1)
    else:
        process.terminate()
        raise AssertionError("HTTP MCP 没有启动")
    fake = FakeProvider([StreamEvent.token("[]"), StreamEvent.done(Usage())])
    try:
        with TestClient(create_app()) as client:
            _login(client)
            client.app.state.llm_runner.use_provider("ollama", fake)
            expert_id, session_id = _expert(client)
            created = client.post(
                "/api/mcp",
                json={
                    "name": "回显 HTTP",
                    "transport": "http",
                    "url": f"http://127.0.0.1:{port}/mcp",
                    "expert_ids": [expert_id],
                },
            )
            assert created.status_code == 200, created.text
            server_id = str(created.json()["id"])
            ready = _wait_status(client, server_id, "connected")
            tools = ready["tools"]
            assert isinstance(tools, list) and tools
            assert tools[0]["name"] == "echo"
            public_name = str(tools[0]["public_name"])
            empty = [StreamEvent.token("[]"), StreamEvent.done(Usage())]
            fake.enqueue([_tool_script(public_name), _reply("已收到：上海"), empty])
            events = _chat(client, session_id, "用 HTTP 回显上海")
            assert any(event.get("delta") == "已收到：上海" for _name, event in events)
            audits = client.get("/api/audit", params={"tool": public_name})
            assert any("已收到：上海" in str(item["result"]) for item in audits.json()["entries"])
    finally:
        process.terminate()
        process.wait(timeout=5)


@pytest.mark.slow
def test_call_timeout_is_told_to_the_model(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    monkeypatch.setattr("waimaoban.mcp.registry.CALL_TIMEOUT_SECONDS", 0.05)

    class _Hang:
        async def list_tools(self) -> list[DiscoveredTool]:
            return [_echo_tool()]

        async def call_tool(self, name: str, arguments: dict[str, object]) -> str:
            _ = name, arguments
            await asyncio.sleep(30)
            return "晚了"

        async def aclose(self) -> None:
            return None

    async def _open(_record: object, _credential: str) -> _Hang:
        return _Hang()

    fake = FakeProvider([StreamEvent.token("[]"), StreamEvent.done(Usage())])
    with TestClient(create_app()) as client:
        _login(client)
        client.app.state.llm_runner.use_provider("ollama", fake)
        client.app.state.mcp._opener = _open
        expert_id, session_id = _expert(client)
        created = client.post(
            "/api/mcp",
            json={
                "name": "很慢",
                "transport": "stdio",
                "command": sys.executable,
                "expert_ids": [expert_id],
            },
        )
        assert created.status_code == 200, created.text
        server_id = str(created.json()["id"])
        ready = _wait_status(client, server_id, "connected")
        tools = ready["tools"]
        assert isinstance(tools, list) and tools
        public_name = str(tools[0]["public_name"])
        empty = [StreamEvent.token("[]"), StreamEvent.done(Usage())]
        fake.enqueue(
            [
                _tool_script(public_name),
                _reply("请稍后重试"),
                empty,
            ]
        )
        events = _chat(client, session_id, "调用很慢的工具")
        assert any(event.get("delta") == "请稍后重试" for _name, event in events)
        told = any(
            "MCP 工具调用超时，请稍后重试" in message.content
            for item in fake.calls
            for message in item.messages
        )
        assert told


def test_require_approval_does_not_run_until_denied(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    called = {"n": 0}

    class _Ready:
        async def list_tools(self) -> list[DiscoveredTool]:
            return [_echo_tool()]

        async def call_tool(self, name: str, arguments: dict[str, object]) -> str:
            _ = name, arguments
            called["n"] += 1
            return "已收到：上海"

        async def aclose(self) -> None:
            return None

    async def _open(_record: object, _credential: str) -> _Ready:
        return _Ready()

    with TestClient(create_app()) as client:
        _login(client)
        client.app.state.mcp._opener = _open
        expert_id, _session_id = _expert(client)
        created = client.post(
            "/api/mcp",
            json={
                "name": "要审批",
                "transport": "stdio",
                "command": sys.executable,
                "require_approval": True,
                "expert_ids": [expert_id],
            },
        )
        assert created.status_code == 200, created.text
        server_id = str(created.json()["id"])
        ready = _wait_status(client, server_id, "connected")
        tools = ready["tools"]
        assert isinstance(tools, list) and tools
        public_name = str(tools[0]["public_name"])
        me = client.get("/api/auth/me")
        assert me.status_code == 200, me.text
        user_id = str(me.json()["id"])

        async def _begin() -> str:
            step = await client.app.state.tool_bus.begin(
                ToolContext(expert_id, user_id, user_id, tmp_path),
                ToolCall(name=public_name, args={"text": "上海"}, call_id="call-approval"),
            )
            if step.pending is None:
                return ""
            return step.pending.approval_id

        approval_id = client.portal.call(_begin)
        assert approval_id
        assert called["n"] == 0
        denied = client.post(f"/api/approvals/{approval_id}/deny")
        assert denied.status_code == 200, denied.text
        assert called["n"] == 0
        audits = client.get("/api/audit", params={"tool": public_name})
        assert any("已拒绝" in str(item["result"]) for item in audits.json()["entries"])
