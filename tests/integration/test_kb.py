"""知识库上传、检索和对话引用。"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from waimaoban.cli import main
from waimaoban.kb import MISS_MESSAGE, FakeEmbedder
from waimaoban.llm import FakeProvider, StreamEvent, Usage
from waimaoban.server import create_app

_QUOTE = "海运整箱报价底线是每个集装箱 1200 美元，上海港出运。"


def _init(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(tmp_path))
    result = CliRunner().invoke(
        main,
        ["init", "--username", "admin", "--password", "Admin1234"],
    )
    assert result.exit_code == 0, result.output


def _login(client: TestClient, username: str = "admin", password: str = "Admin1234") -> None:
    response = client.post(

        "/api/auth/login",

        json={"username": username, "password": password, "profile": "trade"}

    )
    assert response.status_code == 200, response.text
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"


@contextmanager
def _client() -> Iterator[TestClient]:
    with TestClient(create_app()) as client:
        client.app.state.kb.use_embedder(FakeEmbedder())
        _login(client)
        yield client


def _model(client: TestClient) -> str:
    response = client.post(
        "/api/models",
        json={
            "provider": "ollama",
            "model_name": "fake-embed",
            "base_url": "http://127.0.0.1:11434",
        },
    )
    assert response.status_code == 200, response.text
    model_id = response.json()["id"]
    assert isinstance(model_id, str)
    return model_id


def _wait_docs(client: TestClient, kb_id: str) -> list[dict[str, object]]:
    docs: list[dict[str, object]] = []
    for _ in range(40):

        async def _join() -> None:
            tasks = list(client.app.state.kb._tasks)
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)

        client.portal.call(_join)
        response = client.get(f"/api/kb/{kb_id}/docs")
        assert response.status_code == 200, response.text
        body = response.json()["docs"]
        assert isinstance(body, list)
        docs = body
        if docs and all(item["status"] in {"done", "failed"} for item in docs):
            return docs
        time.sleep(0.05)
    raise AssertionError(docs)


def _sse(payload: str) -> list[tuple[str, object]]:
    events: list[tuple[str, object]] = []
    name = ""
    data: list[str] = []
    for line in payload.splitlines():
        if line.startswith("event:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data.append(line.split(":", 1)[1].strip())
        elif line == "" and name:
            events.append((name, json.loads("".join(data))))
            name = ""
            data = []
    return events


def _chat(client: TestClient, session_id: str, content: str) -> list[tuple[str, object]]:
    with client.stream(
        "POST",
        f"/api/sessions/{session_id}/chat",
        json={"content": content},
    ) as response:
        raw = response.read().decode("utf-8")
        assert response.status_code == 200, raw
    return _sse(raw)


def test_upload_search_and_chat_refs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    script = [StreamEvent.token("按资料回答。"), StreamEvent.done(Usage(2, 2))]
    fake = FakeProvider(script)
    with _client() as client:
        client.app.state.llm_runner.use_provider("ollama", fake)
        model_id = _model(client)
        denied = client.post("/api/kb", json={"name": ""})
        assert denied.status_code == 400
        assert denied.json()["message"] == "请填写知识库名称"
        created = client.post("/api/kb", json={"name": "海运报价", "embedding_model_id": model_id})
        assert created.status_code == 200, created.text
        kb_id = created.json()["id"]
        uploaded = client.post(
            f"/api/kb/{kb_id}/docs",
            files={"file": ("报价.txt", f"# 报价\n\n{_QUOTE}\n".encode(), "text/plain")},
        )
        assert uploaded.status_code == 200, uploaded.text
        assert uploaded.json()["status"] == "pending"
        assert uploaded.json()["duplicate"] is False
        docs = _wait_docs(client, kb_id)
        assert docs[0]["status"] == "done", docs
        assert docs[0]["filename"] == "报价.txt"
        job = client.get(f"/api/kb/jobs/{docs[0]['job_id']}")
        assert job.status_code == 200
        assert job.json()["status"] == "done"

        again = client.post(
            f"/api/kb/{kb_id}/docs",
            files={"file": ("报价.txt", f"# 报价\n\n{_QUOTE}\n".encode(), "text/plain")},
        )
        assert again.status_code == 200
        assert again.json()["duplicate"] is True
        assert again.json()["message"] == "文档已存在，已跳过重复摄取"

        found = client.post("/api/kb/search", json={"query": "海运整箱报价底线", "kb_ids": [kb_id]})
        assert found.status_code == 200, found.text
        hits = found.json()["hits"]
        assert hits
        assert hits[0]["doc"] == "报价.txt"
        assert "1200" in hits[0]["quote"]
        missed = client.post("/api/kb/search", json={"query": "今天天气怎么样", "kb_ids": [kb_id]})
        assert missed.json()["hits"] == []
        assert missed.json()["message"] == MISS_MESSAGE

        expert = client.post(
            "/api/experts",
            json={"name": "报价助手", "persona": "general", "model_id": model_id},
        )
        assert expert.status_code == 200, expert.text
        session = client.post(
            "/api/sessions",
            json={"expert_id": expert.json()["id"], "title": "报价"},
        )
        assert session.status_code == 200, session.text
        session_id = session.json()["id"]
        events = _chat(client, session_id, "海运整箱报价底线是多少")
        refs = [item for name, item in events if name == "refs"]
        assert refs and isinstance(refs[0], list)
        assert refs[0][0]["doc"] == "报价.txt"
        assert "1200" in refs[0][0]["quote"]
        text = "".join(
            item["delta"]
            for name, item in events
            if name == "token" and isinstance(item, dict)
        )
        assert "来源[1]" in text
        assert "报价.txt" in text
        system = fake.calls[0].messages[0].content
        assert "海运整箱报价底线" in system
        assert "来源[1]" in system

        miss_events = _chat(client, session_id, "今天天气怎么样")
        miss_text = "".join(
            item["delta"]
            for name, item in miss_events
            if name == "token" and isinstance(item, dict)
        )
        assert MISS_MESSAGE in miss_text
        assert not [item for name, item in miss_events if name == "refs"]

        outsider = client.post(
            "/api/users",
            json={"username": "userb", "password": "Userb1234", "role": "user", "profile": "trade"},
        )
        assert outsider.status_code == 200, outsider.text
        _login(client, "userb", "Userb1234")
        hidden = client.get(f"/api/kb/{kb_id}/docs")
        assert hidden.status_code == 404
        blocked = client.post("/api/kb", json={"name": "想共享", "shared": True})
        assert blocked.status_code == 400
        assert blocked.json()["message"] == "只有管理员可以把知识库共享给其他用户"

        _login(client)
        shared = client.patch(f"/api/kb/{kb_id}", json={"shared": True})
        assert shared.status_code == 200, shared.text
        assert shared.json()["shared"] is True
        _login(client, "userb", "Userb1234")
        visible = client.get("/api/kb")
        assert any(item["id"] == kb_id for item in visible.json()["knowledge_bases"])
        forbidden = client.post(
            f"/api/kb/{kb_id}/docs",
            files={"file": ("extra.txt", b"extra", "text/plain")},
        )
        assert forbidden.status_code == 400
        assert forbidden.json()["message"] == "只能向自己的知识库上传文档"
