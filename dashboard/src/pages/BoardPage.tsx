/** 外贸询盘五态看板。只记录进度，不发送回复。 */

import { App, Button, Card, Empty, Form, Input, Select, Typography } from "antd"
import { useEffect, useState } from "react"

import { ApiError, api } from "../api"

const STAGES = ["待处理", "处理中", "已报价", "已成交", "已流失"] as const

interface Inquiry {
  id: string
  company: string
  country: string
  source: string
  salesperson: string
  summary: string
  status: string
}

interface FunnelGroup {
  name: string
  total: number
  counts: Record<string, number>
}

interface Funnel {
  columns: { status: string; count: number }[]
  by_salesperson: FunnelGroup[]
  by_source: FunnelGroup[]
  by_country: FunnelGroup[]
}

interface Draft {
  company: string
  country?: string
  source?: string
  salesperson?: string
  summary?: string
}

interface Filters {
  salesperson?: string
  source?: string
  country?: string
}

export function BoardPage() {
  const { message } = App.useApp()
  const [items, setItems] = useState<Inquiry[]>([])
  const [stats, setStats] = useState<Funnel | null>(null)
  const [filters, setFilters] = useState<Filters>({})

  async function reload(next: Filters = filters): Promise<void> {
    const query = new URLSearchParams()
    if (next.salesperson?.trim()) {
      query.set("salesperson", next.salesperson.trim())
    }
    if (next.source?.trim()) {
      query.set("source", next.source.trim())
    }
    if (next.country?.trim()) {
      query.set("country", next.country.trim())
    }
    const text = query.toString()
    const suffix = text ? `?${text}` : ""
    const [list, funnel] = await Promise.all([
      api<{ inquiries: Inquiry[] }>(`/api/trade/inquiries${suffix}`),
      api<Funnel>(`/api/trade/inquiries/funnel${suffix}`),
    ])
    setItems(list.inquiries)
    setStats(funnel)
  }

  useEffect(() => {
    void reload({}).catch((caught: unknown) => {
      message.error(caught instanceof ApiError ? caught.message : "看板加载失败")
    })
  }, [])

  async function create(values: Draft): Promise<void> {
    try {
      await api("/api/trade/inquiries", {
        method: "POST",
        body: JSON.stringify({
          company: values.company,
          country: values.country ?? "",
          source: values.source ?? "",
          salesperson: values.salesperson ?? "",
          summary: values.summary ?? "",
        }),
      })
      message.success("已记入待处理")
      await reload()
    } catch (caught) {
      message.error(caught instanceof ApiError ? caught.message : "记入失败")
    }
  }

  async function move(item: Inquiry, status: string): Promise<void> {
    try {
      await api(`/api/trade/inquiries/${item.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      })
      await reload()
    } catch (caught) {
      message.error(caught instanceof ApiError ? caught.message : "状态更新失败")
    }
  }

  return (
    <div className="board-page">
      <Typography.Title level={4}>业务看板</Typography.Title>
      <Typography.Paragraph type="secondary">
        询盘按待处理、处理中、已报价、已成交、已流失排列。这里只记录进度，不会自动回复客户。
      </Typography.Paragraph>
      <Card title="记入询盘">
        <Form layout="inline" onFinish={(values: Draft) => void create(values)}>
          <Form.Item name="company" rules={[{ required: true, message: "请填写客户名称" }]}>
            <Input aria-label="客户名称" placeholder="客户名称" />
          </Form.Item>
          <Form.Item name="country">
            <Input aria-label="国家" placeholder="国家" />
          </Form.Item>
          <Form.Item name="source">
            <Input aria-label="来源" placeholder="来源，例如 展会" />
          </Form.Item>
          <Form.Item name="salesperson">
            <Input aria-label="业务员" placeholder="业务员" />
          </Form.Item>
          <Form.Item name="summary">
            <Input aria-label="询盘摘要" placeholder="摘要" />
          </Form.Item>
          <Button type="primary" htmlType="submit">
            记入看板
          </Button>
        </Form>
      </Card>
      <Card title="筛选" style={{ marginTop: 16 }}>
        <Form layout="inline" onFinish={(values: Filters) => {
          setFilters(values)
          void reload(values).catch((caught: unknown) => {
            message.error(caught instanceof ApiError ? caught.message : "筛选失败")
          })
        }}>
          <Form.Item name="salesperson">
            <Input aria-label="按业务员筛选" placeholder="业务员" />
          </Form.Item>
          <Form.Item name="source">
            <Input aria-label="按来源筛选" placeholder="来源" />
          </Form.Item>
          <Form.Item name="country">
            <Input aria-label="按国家筛选" placeholder="国家" />
          </Form.Item>
          <Button htmlType="submit">筛选</Button>
        </Form>
      </Card>
      <div className="board-scroll">
        <div className="board-columns">
          {STAGES.map((stage) => {
            const column = items.filter((item) => item.status === stage)
            const count = stats?.columns.find((item) => item.status === stage)?.count ?? column.length
            return (
              <section key={stage} className="board-column" aria-label={stage}>
                <div className="board-column-title">
                  {stage}
                  <span>{count}</span>
                </div>
                {column.length === 0 ? <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="这一列还没有询盘" /> : null}
                {column.map((item) => (
                  <article key={item.id} className="board-card">
                    <div className="board-card-title">{item.company}</div>
                    <div className="board-card-meta">
                      {[item.country, item.source, item.salesperson].filter(Boolean).join(" · ") || "未填写来源"}
                    </div>
                    {item.summary ? <div className="board-card-summary">{item.summary}</div> : null}
                    <Select
                      aria-label={`${item.company}状态`}
                      value={item.status}
                      style={{ width: "100%", marginTop: 8 }}
                      options={STAGES.map((name) => ({ value: name, label: name }))}
                      onChange={(status) => void move(item, status)}
                    />
                  </article>
                ))}
              </section>
            )
          })}
        </div>
      </div>
      {stats ? (
        <Card title="汇总" style={{ marginTop: 16 }}>
          <Group title="按业务员" groups={stats.by_salesperson} />
          <Group title="按来源" groups={stats.by_source} />
          <Group title="按国家" groups={stats.by_country} />
        </Card>
      ) : null}
    </div>
  )
}

function Group({ title, groups }: { title: string; groups: FunnelGroup[] }) {
  if (groups.length === 0) {
    return <Typography.Paragraph>{title}：还没有询盘</Typography.Paragraph>
  }
  return (
    <Typography.Paragraph>
      {title}：
      {groups.map((item) => `${item.name} ${item.total}`).join("，")}
    </Typography.Paragraph>
  )
}
