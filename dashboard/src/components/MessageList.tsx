/** 把回复渲染为 Markdown，并标出工具调用和引用来源。 */

import { Alert, Button, Collapse, Modal, Space, Tag, Tooltip, Typography } from "antd"
import ReactMarkdown from "react-markdown"
import remarkGfm from "remark-gfm"

import type { Bubble } from "../types"

export function MessageList({
  messages,
  onDecide,
}: {
  messages: Bubble[]
  onDecide?: (approvalId: string, action: "approve" | "deny") => void
}) {
  if (messages.length === 0) {
    return <Typography.Text type="secondary">还没有消息，发送第一条吧</Typography.Text>
  }
  const pending = messages
    .flatMap((item) => item.tools)
    .find((tool) => tool.waiting && tool.approvalId)
  return (
    <>
      {messages.map((item) => (
        <article
          key={item.id}
          className={item.role === "user" ? "message message-user" : "message"}
          aria-label={item.role === "user" ? "我的消息" : "专家回复"}
        >
          <Typography.Text type="secondary">{speaker(item.role)}</Typography.Text>
          {item.content ? (
            <div data-testid="message-content">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{item.content}</ReactMarkdown>
            </div>
          ) : null}
          {item.streaming ? <Typography.Text type="secondary">正在回复…</Typography.Text> : null}
          {item.tools.map((tool, index) => (
            <Collapse
              key={`${item.id}-tool-${index}`}
              data-testid="tool-call"
              items={[
                {
                  key: "tool",
                  label: tool.waiting ? `正在等待批准：${tool.name}` : `正在使用工具：${tool.name}`,
                  children: (
                    <pre>{tool.args === undefined ? "无参数" : JSON.stringify(tool.args, null, 2)}</pre>
                  ),
                },
              ]}
            />
          ))}
          {item.refs.map((ref) => (
            <Tooltip
              key={`${item.id}-${ref.doc}-${ref.chunk ?? 0}`}
              title={refTitle(ref.doc, ref.chunk, ref.quote)}
            >
              <Tag color="blue" aria-label={`引用来源 ${ref.doc}`} data-testid="ref-badge">
                {ref.doc}
              </Tag>
            </Tooltip>
          ))}
          {item.error ? (
            <Alert type="error" showIcon message={item.error} data-testid="stream-error" />
          ) : null}
        </article>
      ))}
      <Modal
        title="工具需要批准"
        open={Boolean(pending && onDecide)}
        footer={null}
        closable={false}
        maskClosable={false}
      >
        {pending && onDecide ? (
          <Space direction="vertical">
            <Typography.Text>{`即将执行 ${pending.name}，请确认是否允许。`}</Typography.Text>
            <pre>{pending.args === undefined ? "无参数" : JSON.stringify(pending.args, null, 2)}</pre>
            <Space>
              <Button type="primary" aria-label="批准" onClick={() => onDecide(pending.approvalId ?? "", "approve")}>
                批准
              </Button>
              <Button danger aria-label="拒绝" onClick={() => onDecide(pending.approvalId ?? "", "deny")}>
                拒绝
              </Button>
            </Space>
          </Space>
        ) : null}
      </Modal>
    </>
  )
}

function speaker(role: string): string {
  if (role === "user") {
    return "我"
  }
  if (role === "assistant") {
    return "专家"
  }
  if (role === "system") {
    return "系统"
  }
  return "工具"
}

function refTitle(doc: string, chunk: number | undefined, quote: string | undefined): string {
  const lines = [`来源：${doc}`]
  if (chunk !== undefined) {
    lines.push(`片段：${chunk}`)
  }
  if (quote) {
    lines.push(quote)
  }
  return lines.join("\n")
}
