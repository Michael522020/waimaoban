"""记录一次本地假模型的首 token 耗时。云端 3 秒指标需要真实密钥，这里不冒充。"""

from __future__ import annotations

import time

from waimaoban.llm import FakeProvider, StreamEvent, Usage


async def measure_first_token() -> float:
    provider = FakeProvider([StreamEvent.token("好"), StreamEvent.done(Usage(1, 1))])
    started = time.perf_counter()
    async for event in provider.stream([], [], "fake"):
        if event.kind == "token":
            return (time.perf_counter() - started) * 1000
    return -1


async def test_local_fake_first_token_is_recorded() -> None:
    elapsed = await measure_first_token()
    assert elapsed >= 0
    assert elapsed < 3000
