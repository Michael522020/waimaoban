"""审批门控：未批准不执行，超时与拒绝都留审计。"""

from __future__ import annotations

import json
import socket
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn
from click.testing import CliRunner
from fastapi.testclient import TestClient

from waimaoban.cli import main
from waimaoban.llm import FakeProvider, StreamEvent, ToolCall, Usage
from waimaoban.server import create_app

ROOT = Path(__file__).resolve().parents[2]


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


def _ready(client: TestClient) -> tuple[str, str]:
    model = client.post(
        "/api/models",
        json={"provider": "ollama", "model_name": "fake-model", "base_url": "http://127.0.0.1:1"},
    )
    assert model.status_code == 200, model.text
    model_id = model.json()["id"]
    expert = client.post(
        "/api/experts",
        json={"name": "助手", "persona": "general", "model_id": model_id},
    )
    assert expert.status_code == 200, expert.text
    expert_id = expert.json()["id"]
    session = client.post("/api/sessions", json={"expert_id": expert_id, "title": "审批"})
    assert session.status_code == 200, session.text
    return str(expert_id), str(session.json()["id"])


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


def _script_tool(name: str, args: dict[str, object], follow: str) -> FakeProvider:
    fake = FakeProvider([StreamEvent.token("[]"), StreamEvent.done(Usage())])
    fake.enqueue(
        [
            [
                StreamEvent.with_tool_calls([ToolCall(name=name, args=args, call_id="call-1")]),
                StreamEvent.done(Usage(1, 1)),
            ],
            [StreamEvent.token(follow), StreamEvent.done(Usage(1, 1))],
            [StreamEvent.token("[]"), StreamEvent.done(Usage())],
        ]
    )
    return fake


def _workspace(client: TestClient, expert_id: str) -> Path:
    response = client.get(f"/api/experts/{expert_id}")
    assert response.status_code == 200
    return Path(str(response.json()["workspace_path"]))


def _audits(client: TestClient, tool: str) -> list[dict[str, object]]:
    response = client.get("/api/audit", params={"tool": tool})
    assert response.status_code == 200, response.text
    items = response.json()["entries"]
    assert isinstance(items, list)
    return items


def test_shell_timeout_does_not_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    fake = _script_tool("shell", {"command": "echo ok> ran.txt"}, "已拒绝")
    with TestClient(create_app()) as client:
        _login(client)
        client.app.state.llm_runner.use_provider("ollama", fake)
        client.app.state.tool_bus.timeout_seconds = 0.05
        expert_id, session_id = _ready(client)
        with client.stream(
            "POST",
            f"/api/sessions/{session_id}/chat",
            json={"content": "执行一下"},
        ) as response:
            raw = response.read().decode("utf-8")
            assert response.status_code == 200, raw
        events = _parse_sse(raw)
        assert [name for name, _event in events if name == "approval"]
        assert not (_workspace(client, expert_id) / "ran.txt").exists()
        matched = _audits(client, "shell")
        assert any("审批超时" in str(item["result"]) for item in matched)


def test_shell_guard_denies_without_running(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    fake = _script_tool("shell", {"command": "rm -rf ."}, "不能执行")
    with TestClient(create_app()) as client:
        _login(client)
        client.app.state.llm_runner.use_provider("ollama", fake)
        expert_id, session_id = _ready(client)
        with client.stream(
            "POST",
            f"/api/sessions/{session_id}/chat",
            json={"content": "删掉工作区"},
        ) as response:
            raw = response.read().decode("utf-8")
            assert response.status_code == 200, raw
        assert (_workspace(client, expert_id) / "SOUL.md").is_file()
        matched = _audits(client, "shell")
        assert any("安全规则拒绝" in str(item["result"]) for item in matched)
        names = [name for name, _event in _parse_sse(raw)]
        assert "approval" not in names


def test_install_skill_enters_system_prompt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    fake = FakeProvider(
        [StreamEvent.token("今天不联网"), StreamEvent.done(Usage(1, 1))]
    )
    fake.enqueue(
        [
            [StreamEvent.token("今天不联网"), StreamEvent.done(Usage(1, 1))],
            [StreamEvent.token("[]"), StreamEvent.done(Usage())],
        ]
    )
    with TestClient(create_app()) as client:
        _login(client)
        client.app.state.llm_runner.use_provider("ollama", fake)
        expert_id, session_id = _ready(client)
        installed = client.post(
            "/api/skills",
            json={
                "source_dir": str(ROOT / "examples" / "skills" / "weather"),
                "expert_id": expert_id,
            },
        )
        assert installed.status_code == 200, installed.text
        assert installed.json()["name"] == "今日天气"
        with client.stream(
            "POST",
            f"/api/sessions/{session_id}/chat",
            json={"content": "今天天气如何"},
        ) as response:
            raw = response.read().decode("utf-8")
            assert response.status_code == 200, raw
        assert fake.calls, raw
        system = next(item.content for item in fake.calls[0].messages if item.role == "system")
        assert "这是示例技能「今日天气」，不会访问外网。" in system


def test_shell_approve_runs_and_deny_does_not(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    approved = _script_tool("shell", {"command": "echo ok> ran.txt"}, "已写好")
    denied = _script_tool("shell", {"command": "echo no> skipped.txt"}, "已取消")
    app = create_app()
    port = _free_port()
    server, thread = _serve(app, port)
    base = f"http://127.0.0.1:{port}"
    try:
        _wait_health(base)
        app.state.tool_bus.timeout_seconds = 8
        with httpx.Client(base_url=base, timeout=20) as client:
            token = _http_login(client)
            client.headers["Authorization"] = f"Bearer {token}"
            expert_id, session_id = _http_ready(client)
            app.state.llm_runner.use_provider("ollama", approved)
            first = _http_chat(base, token, session_id, "写一个文件")
            approval_id = _wait_approval(client)
            decided = client.post(f"/api/approvals/{approval_id}/approve")
            assert decided.status_code == 200, decided.text
            status, events = first.result(10)
            assert status == 200
            assert any(name == "approval" for name, _event in events)
            workspace = _http_workspace(client, expert_id)
            assert (workspace / "ran.txt").is_file()

            app.state.llm_runner.use_provider("ollama", denied)
            second = _http_chat(base, token, session_id, "再写一个")
            approval_id = _wait_approval(client)
            refused = client.post(f"/api/approvals/{approval_id}/deny")
            assert refused.status_code == 200, refused.text
            status, _events = second.result(10)
            assert status == 200
            assert not (workspace / "skipped.txt").exists()
            matched = _http_audits(client, "shell")
            assert any("已拒绝" in str(item["result"]) for item in matched)
    finally:
        server.should_exit = True
        thread.join(5)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _serve(app: object, port: int) -> tuple[uvicorn.Server, threading.Thread]:
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    return server, thread


def _wait_health(base: str) -> None:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            response = httpx.get(f"{base}/api/health", timeout=0.5)
        except httpx.HTTPError:
            time.sleep(0.05)
            continue
        if response.status_code == 200:
            return
        time.sleep(0.05)
    raise AssertionError("服务没有在预期时间内启动")


def _http_login(client: httpx.Client) -> str:
    response = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "Admin1234", "profile": "trade"},
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    assert isinstance(token, str)
    return token


def _http_ready(client: httpx.Client) -> tuple[str, str]:
    model = client.post(
        "/api/models",
        json={"provider": "ollama", "model_name": "fake-model", "base_url": "http://127.0.0.1:1"},
    )
    assert model.status_code == 200, model.text
    expert = client.post(
        "/api/experts",
        json={"name": "助手", "persona": "general", "model_id": model.json()["id"]},
    )
    assert expert.status_code == 200, expert.text
    session = client.post("/api/sessions", json={"expert_id": expert.json()["id"], "title": "审批"})
    assert session.status_code == 200, session.text
    return str(expert.json()["id"]), str(session.json()["id"])


def _http_chat(base: str, token: str, session_id: str, content: str) -> _ChatCall:
    call = _ChatCall(base, token, session_id, content)
    call.start()
    return call


def _wait_approval(client: httpx.Client) -> str:
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        listed = client.get("/api/approvals")
        assert listed.status_code == 200, listed.text
        rows = listed.json()["approvals"]
        if rows:
            return str(rows[0]["id"])
        time.sleep(0.05)
    raise AssertionError("没有出现待审批项")


def _http_workspace(client: httpx.Client, expert_id: str) -> Path:
    response = client.get(f"/api/experts/{expert_id}")
    assert response.status_code == 200, response.text
    return Path(str(response.json()["workspace_path"]))


def _http_audits(client: httpx.Client, tool: str) -> list[dict[str, object]]:
    response = client.get("/api/audit", params={"tool": tool})
    assert response.status_code == 200, response.text
    items = response.json()["entries"]
    assert isinstance(items, list)
    return items


class _ChatCall:
    def __init__(self, base: str, token: str, session_id: str, content: str) -> None:
        self._base = base
        self._token = token
        self._session_id = session_id
        self._content = content
        self._thread: threading.Thread | None = None
        self.status = 0
        self.events: list[tuple[str, dict[str, object]]] = []
        self.error: BaseException | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def result(self, timeout: float) -> tuple[int, list[tuple[str, dict[str, object]]]]:
        assert self._thread is not None
        self._thread.join(timeout)
        if self.error is not None:
            raise self.error
        if self._thread.is_alive():
            raise AssertionError("对话没有在预期时间内结束")
        return self.status, self.events

    def _run(self) -> None:
        try:
            with httpx.Client(base_url=self._base, timeout=20) as client, client.stream(
                "POST",
                f"/api/sessions/{self._session_id}/chat",
                headers={"Authorization": f"Bearer {self._token}"},
                json={"content": self._content},
            ) as response:
                raw = response.read().decode("utf-8")
                self.status = response.status_code
                self.events = _parse_sse(raw)
        except BaseException as exc:
            self.error = exc

