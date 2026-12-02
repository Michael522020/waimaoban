/** 会话列表和流式回复。 */

import { App, Button, Empty, Input, Select } from "antd"
import { useEffect, useRef, useState } from "react"

import { ApiError, api, getToken, notifyUnauthorized } from "../api"
import { MessageList } from "../components/MessageList"
import { applySse, createSseParser, parseRefs } from "../sse"
import type { Bubble, Expert, HistoryMessage, SessionInfo } from "../types"

export function ChatPage() {
  const { message } = App.useApp()
  const [experts, setExperts] = useState<Expert[]>([])
  const [expertId, setExpertId] = useState<string>()
  const [sessions, setSessions] = useState<SessionInfo[]>([])
  const [sessionId, setSessionId] = useState<string>()
  const [messages, setMessages] = useState<Bubble[]>([])
  const [draft, setDraft] = useState("")
  const [sending, setSending] = useState(false)
  const abortRef = useRef<AbortController | null>(null)

  useEffect(() => {
    void api<{ experts: Expert[] }>("/api/experts")
      .then((body) => setExperts(body.experts))
      .catch((error: unknown) => message.error(error instanceof ApiError ? error.message : "专家加载失败"))
  }, [])

  useEffect(() => {
    if (!expertId) {
      setSessions([])
      setSessionId(undefined)
      return
    }
    void api<{ sessions: SessionInfo[] }>(`/api/sessions?expert_id=${encodeURIComponent(expertId)}`)
      .then((body) => {
        setSessions(body.sessions)
        setSessionId(body.sessions[0]?.id)
      })
      .catch((error: unknown) => message.error(error instanceof ApiError ? error.message : "会话加载失败"))
  }, [expertId])

  useEffect(() => {
    abortRef.current?.abort()
    if (!sessionId) {
      setMessages([])
      return
    }
    void loadHistory(sessionId).catch((error: unknown) => {
      message.error(error instanceof ApiError ? error.message : "消息加载失败")
    })
  }, [sessionId])

  async function loadHistory(id: string): Promise<void> {
    const body = await api<{ messages: HistoryMessage[] }>(`/api/sessions/${id}/messages?page_size=100`)
    setMessages(body.messages.map(toBubble))
  }

  async function createSession(): Promise<void> {
    if (!expertId) {
      return
    }
    const created = await api<SessionInfo>("/api/sessions", {
      method: "POST",
      body: JSON.stringify({ expert_id: expertId }),
    })
    setSessions((current) => [created, ...current])
    setSessionId(created.id)
  }

  async function send(): Promise<void> {
    const content = draft.trim()
    if (!content || !sessionId || sending) {
      return
    }
    setDraft("")
    setSending(true)
    setMessages((current) => [
      ...current,
      { id: `user-${Date.now()}`, role: "user", content, tools: [], refs: [], streaming: false },
    ])
    const controller = new AbortController()
    abortRef.current = controller
    try {
      const response = await fetch(`/api/sessions/${sessionId}/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${getToken() ?? ""}`,
        },
        body: JSON.stringify({ content }),
        signal: controller.signal,
      })
      if (response.status === 401) {
        notifyUnauthorized()
        return
      }
      if (!response.ok || !response.body) {
        const body = (await response.json().catch(() => ({}))) as { message?: string }
        setMessages((current) => applySse(current, "error", { message: body.message || "发送失败" }))
        return
      }
      const parser = createSseParser((event, data) => {
        setMessages((current) => applySse(current, event, data))
      })
      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      while (true) {
        const chunk = await reader.read()
        if (chunk.done) {
          break
        }
        parser.push(decoder.decode(chunk.value, { stream: true }))
      }
      parser.push(decoder.decode())
      parser.flush()
      await loadHistory(sessionId)
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") {
        return
      }
      setMessages((current) => applySse(current, "error", { message: "连接中断，请重试" }))
    } finally {
      setSending(false)
      abortRef.current = null
    }
  }

  async function stop(): Promise<void> {
    if (!sessionId) {
      return
    }
    try {
      const result = await api<{ message: string }>(`/api/sessions/${sessionId}/stop`, { method: "POST" })
      message.info(result.message)
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "停止失败")
    }
    abortRef.current?.abort()
  }

  async function decide(approvalId: string, action: "approve" | "deny"): Promise<void> {
    try {
      await api(`/api/approvals/${approvalId}/${action}`, { method: "POST" })
      setMessages((current) =>
        current.map((bubble) => ({
          ...bubble,
          tools: bubble.tools.map((tool) =>
            tool.approvalId === approvalId ? { ...tool, waiting: false } : tool,
          ),
        })),
      )
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "审批失败")
    }
  }

  return (
    <div className="chat-shell">
      <aside className="chat-side" aria-label="会话列表">
        <Select
          aria-label="选择专家"
          placeholder="选择专家"
          value={expertId}
          options={experts.map((item) => ({ value: item.id, label: item.name }))}
          onChange={setExpertId}
        />
        <Button className="new-session" aria-label="新建会话" disabled={!expertId} onClick={() => void createSession()}>
          新建会话
        </Button>
        <div className="session-label">最近</div>
        <div className="session-list">
          {sessions.length === 0 ? (
            <Empty description="还没有会话" />
          ) : (
            sessions.map((item) => (
              <button
                key={item.id}
                type="button"
                className={item.id === sessionId ? "session-item is-active" : "session-item"}
                aria-current={item.id === sessionId ? "true" : undefined}
                onClick={() => setSessionId(item.id)}
              >
                {item.title || "新会话"}
              </button>
            ))
          )}
        </div>
      </aside>
      <section className="chat-main">
        <div className="chat-messages" aria-label="消息">
          <div className="chat-thread">
            {experts.length === 0 ? (
              <Empty description="请先创建专家" />
            ) : (
              <MessageList messages={messages} onDecide={(approvalId, action) => void decide(approvalId, action)} />
            )}
          </div>
        </div>
        <div className="composer-dock">
          <div className="composer-card">
            <Input.TextArea
              aria-label="消息输入"
              placeholder="描述要处理的事，按回车发送"
              value={draft}
              variant="borderless"
              autoSize={{ minRows: 2, maxRows: 6 }}
              disabled={!sessionId}
              onChange={(event) => setDraft(event.target.value)}
              onPressEnter={(event) => {
                if (!event.shiftKey) {
                  event.preventDefault()
                  void send()
                }
              }}
            />
            <div className="composer-actions">
              <Button aria-label="停止生成" disabled={!sending} onClick={() => void stop()}>
                停止
              </Button>
              <Button type="primary" aria-label="发送" disabled={!sessionId || sending} onClick={() => void send()}>
                发送
              </Button>
            </div>
          </div>
        </div>
      </section>
    </div>
  )
}

function toBubble(item: HistoryMessage): Bubble {
  return {
    id: item.id,
    role: item.role,
    content: item.content,
    tools: (item.tool_calls ?? []).map((tool) => ({
      name: tool.name || "工具",
      args: tool.args,
      waiting: false,
    })),
    refs: parseRefs(item.refs),
    error: item.status === "failed" ? "回复未完成" : undefined,
    streaming: false,
  }
}
