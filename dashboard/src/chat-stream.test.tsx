import { render, screen } from "@testing-library/react"
import { App as AntApp, ConfigProvider } from "antd"
import zhCN from "antd/locale/zh_CN"
import { useState } from "react"
import { describe, expect, it } from "vitest"

import { MessageList } from "./components/MessageList"
import { applySse } from "./sse"
import type { Bubble } from "./types"

function Harness() {
  const [messages, setMessages] = useState<Bubble[]>([])
  return (
    <ConfigProvider locale={zhCN}>
      <AntApp>
        <button
          type="button"
          onClick={() => {
            let next: Bubble[] = []
            next = applySse(next, "token", { delta: "你好" })
            next = applySse(next, "token", { delta: "，周报" })
            next = applySse(next, "tool_call", { name: "memory_search", args: {}, call_id: "1" })
            next = applySse(next, "refs", [{ doc: "报价单.pdf", chunk: 3, quote: "海运" }])
            next = applySse(next, "error", { message: "模型暂时不可用" })
            setMessages(next)
          }}
        >
          播放
        </button>
        <MessageList messages={messages} />
      </AntApp>
    </ConfigProvider>
  )
}

describe("消息流", () => {
  it("显示增量文本、工具和引用", async () => {
    const { default: userEvent } = await import("@testing-library/user-event")
    const user = userEvent.setup()
    render(<Harness />)
    await user.click(screen.getByRole("button", { name: "播放" }))
    expect(screen.getByText("你好，周报")).toBeInTheDocument()
    expect(screen.getByText("正在使用工具：memory_search")).toBeInTheDocument()
    expect(screen.getByText("报价单.pdf")).toBeInTheDocument()
    expect(screen.getByText("模型暂时不可用")).toBeInTheDocument()
  })
})
