"""本地假模型的首 token 计时。云端是否小于 3 秒要另用真实密钥测量。"""

from __future__ import annotations

import asyncio
import time

from waimaoban.llm import FakeProvider, StreamEvent, Usage


async def main() -> None:
    provider = FakeProvider([StreamEvent.token("好"), StreamEvent.done(Usage(1, 1))])
    started = time.perf_counter()
    async for event in provider.stream([], [], "fake"):
        if event.kind == "token":
            elapsed = (time.perf_counter() - started) * 1000
            print(f"本地假模型首 token {elapsed:.2f} 毫秒。这不是云端接口的测量结果。")
            return
    print("没有收到首 token")


if __name__ == "__main__":
    asyncio.run(main())
