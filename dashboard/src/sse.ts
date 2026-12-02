/** 解析聊天接口的 SSE，并把事件折叠进一条回复。 */

import type { Bubble, SourceRef, ToolUse } from "./types"

export interface SsePiece {
  event: string
  data: unknown
}

export function createSseParser(onEvent: (event: string, data: unknown) => void): {
  push: (chunk: string) => void
  flush: () => void
} {
  let buffer = ""
  const push = (chunk: string): void => {
    buffer += chunk
    const parts = buffer.split(/\n\n/)
    buffer = parts.pop() ?? ""
    for (const part of parts) {
      const piece = parseBlock(part)
      if (piece) {
        onEvent(piece.event, piece.data)
      }
    }
  }
  return {
    push,
    flush: () => {
      if (buffer.trim()) {
        push("\n\n")
      }
    },
  }
}

export function parseBlock(block: string): SsePiece | null {
  let event = "message"
  const dataLines: string[] = []
  for (const line of block.split(/\r?\n/)) {
    if (!line || line.startsWith(":")) {
      continue
    }
    if (line.startsWith("event:")) {
      event = line.slice(6).trim()
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trim())
    }
  }
  if (dataLines.length === 0) {
    return null
  }
  const raw = dataLines.join("")
  try {
    return { event, data: JSON.parse(raw) as unknown }
  } catch {
    return { event, data: raw }
  }
}

export function applySse(messages: Bubble[], event: string, data: unknown): Bubble[] {
  if (!["token", "tool_call", "refs", "error", "done", "approval"].includes(event)) {
    return messages
  }
  const next = messages.slice()
  const previous = next[next.length - 1]
  const bubble: Bubble =
    previous && previous.role === "assistant" && previous.streaming
      ? { ...previous, tools: previous.tools.slice(), refs: previous.refs.slice() }
      : {
          id: `live-${next.length}`,
          role: "assistant",
          content: "",
          tools: [],
          refs: [],
          streaming: true,
        }
  if (!(previous && previous.role === "assistant" && previous.streaming)) {
    next.push(bubble)
  } else {
    next[next.length - 1] = bubble
  }
  if (event === "token") {
    bubble.content += field(data, "delta")
  } else if (event === "tool_call") {
    bubble.tools.push(toolFrom(data, false))
  } else if (event === "approval") {
    const name = field(data, "tool") || "工具"
    const approvalId = field(data, "approval_id")
    const index = lastMatchingTool(bubble.tools, name)
    if (index >= 0) {
      const current = bubble.tools[index]
      bubble.tools[index] = {
        name: current?.name ?? name,
        args: current?.args ?? record(data)?.args,
        waiting: true,
        approvalId,
      }
    } else {
      bubble.tools.push({
        name,
        args: record(data)?.args,
        waiting: true,
        approvalId,
      })
    }
  } else if (event === "refs") {
    bubble.refs = parseRefs(data)
  } else if (event === "error") {
    bubble.error = field(data, "message") || "回复失败"
    bubble.streaming = false
  } else if (event === "done") {
    const messageId = field(data, "message_id")
    if (messageId) {
      bubble.id = messageId
    }
    bubble.streaming = false
  }
  return next
}

export function parseRefs(data: unknown): SourceRef[] {
  if (!Array.isArray(data)) {
    return []
  }
  return data.flatMap((item) => {
    if (!item || typeof item !== "object" || !("doc" in item) || typeof item.doc !== "string") {
      return []
    }
    const chunk = "chunk" in item && typeof item.chunk === "number" ? item.chunk : undefined
    const quote = "quote" in item && typeof item.quote === "string" ? item.quote : undefined
    return [{ doc: item.doc, chunk, quote }]
  })
}

function lastMatchingTool(tools: ToolUse[], name: string): number {
  for (let index = tools.length - 1; index >= 0; index -= 1) {
    const tool = tools[index]
    if (tool && tool.name === name && !tool.approvalId) {
      return index
    }
  }
  return -1
}

function toolFrom(data: unknown, waiting: boolean): ToolUse {
  return {
    name: field(data, "name") || "工具",
    args: record(data)?.args,
    waiting,
  }
}

function record(data: unknown): Record<string, unknown> | null {
  if (!data || typeof data !== "object" || Array.isArray(data)) {
    return null
  }
  return data as Record<string, unknown>
}

function field(data: unknown, key: string): string {
  const value = record(data)?.[key]
  return typeof value === "string" ? value : ""
}
