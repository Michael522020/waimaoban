import { describe, expect, it } from "vitest"

import { applySse, createSseParser } from "./sse"
import type { Bubble } from "./types"

describe("SSE 解析", () => {
  it("跨分片拼出 token、工具和引用", () => {
    const seen: { event: string; data: unknown }[] = []
    const parser = createSseParser((event, data) => seen.push({ event, data }))
    parser.push('event: token\ndata: {"delta":"你')
    parser.push('好"}\n\nevent: tool_call\ndata: {"name":"memory_search","args":{},"call_id":"1"}\n\n')
    parser.flush()
    expect(seen).toEqual([
      { event: "token", data: { delta: "你好" } },
      { event: "tool_call", data: { name: "memory_search", args: {}, call_id: "1" } },
    ])
  })

  it("把事件渲染成一条回复", () => {
    let messages: Bubble[] = []
    messages = applySse(messages, "token", { delta: "你好" })
    messages = applySse(messages, "token", { delta: "，周报" })
    messages = applySse(messages, "tool_call", { name: "memory_search", args: { q: "客户" }, call_id: "1" })
    messages = applySse(messages, "refs", [{ doc: "报价单.pdf", chunk: 3, quote: "海运" }])
    messages = applySse(messages, "error", { code: "llm_error", message: "模型暂时不可用" })
    expect(messages).toHaveLength(1)
    expect(messages[0]?.content).toBe("你好，周报")
    expect(messages[0]?.tools[0]?.name).toBe("memory_search")
    expect(messages[0]?.refs[0]?.doc).toBe("报价单.pdf")
    expect(messages[0]?.error).toBe("模型暂时不可用")
    expect(messages[0]?.streaming).toBe(false)
  })

  it("审批事件挂到同名工具上", () => {
    let messages: Bubble[] = []
    messages = applySse(messages, "tool_call", {
      name: "weather_today",
      args: { city: "上海" },
      call_id: "c1",
    })
    messages = applySse(messages, "approval", {
      approval_id: "ap-1",
      tool: "weather_today",
      args: { city: "上海" },
    })
    expect(messages[0]?.tools).toHaveLength(1)
    expect(messages[0]?.tools[0]?.waiting).toBe(true)
    expect(messages[0]?.tools[0]?.approvalId).toBe("ap-1")
  })
})
