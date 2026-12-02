/** 跨境工作台：雷达、跟款、预测、脚本、评论和独立站。 */

import { Alert, App, Button, Card, Form, Input, Select, Space, Table, Tabs, Tag, Typography } from "antd"
import { useEffect, useState } from "react"

import { ApiError, api } from "../api"
import type { Expert } from "../types"

interface RadarCard {
  id: string
  keyword: string
  category: string
}

interface Dimension {
  dimension: string
  missing: boolean
  value: number | null
  note: string
}

interface Report {
  keyword: string
  missing: string[]
  dimensions: Dimension[]
  disclaimer?: string
}

interface Direction {
  name: string
  audience: string
  price_band: string
  check: string
}

interface FollowResult {
  refused: boolean
  message: string
  selling_points?: string[]
  pains?: string[]
  traffic?: string
  directions?: Direction[]
  risk_notice?: string
}

interface Factor {
  name: string
  weight: number
  value: number | null
  note: string
}

interface PlanFile {
  name: string
  text: string
}

interface PlanResult {
  created: boolean
  score: { score: number; threshold: number; factors: Factor[] }
  contents: PlanFile[]
  reminders: { name: string }[]
}

interface ScriptResult {
  refused?: boolean
  message?: string
  hook?: string
  shots?: string[]
  voice?: string
  captions?: string
  bgm?: string
  disclaimer?: string
}

interface CommentDraft {
  comment: string
  sentiment: string
  draft: string
  sent: boolean
}

const FACTORS = ["搜索量增量", "社媒讨论增速", "评论增速", "季节性"]
const CSV_HINT = "dimension,value\n搜索量增量,80\n社媒讨论增速,20\n评论增速,5\n价格带分布,19.9"

export function KuajingPage() {
  const { message } = App.useApp()
  const [cards, setCards] = useState<RadarCard[]>([])
  const [cardId, setCardId] = useState("")
  const [report, setReport] = useState<Report | null>(null)
  const [alerts, setAlerts] = useState<string[]>([])
  const [follow, setFollow] = useState<FollowResult | null>(null)
  const [experts, setExperts] = useState<Expert[]>([])
  const [plan, setPlan] = useState<PlanResult | null>(null)
  const [script, setScript] = useState<ScriptResult | null>(null)
  const [drafts, setDrafts] = useState<CommentDraft[]>([])
  const [site, setSite] = useState<{ alerts: string[]; reachable: boolean; ssl_days: number | null } | null>(null)
  const [articles, setArticles] = useState<{ title: string; body: string; status: string }[]>([])
  const [usage, setUsage] = useState<{ provider: string; units: number }[]>([])
  const [usageTotal, setUsageTotal] = useState(0)

  useEffect(() => {
    void refreshCards()
    void api<{ experts: Expert[] }>("/api/experts")
      .then((result) => setExperts(result.experts))
      .catch(() => setExperts([]))
    void loadUsage()
  }, [])

  async function refreshCards(): Promise<void> {
    const result = await api<{ cards: RadarCard[] }>("/api/kuajing/radar/cards")
    setCards(result.cards)
  }

  async function loadUsage(): Promise<void> {
    try {
      const result = await api<{ items: { provider: string; units: number }[]; total: number }>("/api/kuajing/usage")
      setUsage(result.items)
      setUsageTotal(result.total)
    } catch {
      setUsage([])
    }
  }

  async function createCard(values: { keyword: string; category?: string }): Promise<void> {
    try {
      const card = await api<RadarCard>("/api/kuajing/radar/cards", {
        method: "POST",
        body: JSON.stringify({ keyword: values.keyword, category: values.category ?? "" }),
      })
      setCardId(card.id)
      await refreshCards()
      message.success("已建立跟踪卡")
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "跟踪卡创建失败")
    }
  }

  async function importCsv(values: { csv: string }): Promise<void> {
    if (!cardId) {
      message.warning("请先选择或新建跟踪卡")
      return
    }
    try {
      const result = await api<{ report: Report; alerts: string[] }>(`/api/kuajing/radar/cards/${cardId}/import`, {
        method: "POST",
        body: JSON.stringify({ csv: values.csv }),
      })
      setReport(result.report)
      setAlerts(result.alerts)
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "周报生成失败")
    }
  }

  async function analyze(values: { text: string; price?: string; reviews?: string }): Promise<void> {
    try {
      const result = await api<FollowResult>("/api/kuajing/follow", {
        method: "POST",
        body: JSON.stringify({
          text: values.text,
          price: values.price ? Number(values.price) : 0,
          reviews: (values.reviews ?? "")
            .split("\n")
            .map((item) => item.trim())
            .filter(Boolean),
        }),
      })
      setFollow(result)
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "跟款失败")
    }
  }

  async function predict(values: { expert_id: string; keyword: string } & Record<string, string>): Promise<void> {
    const factors: Record<string, number> = {}
    for (const name of FACTORS) {
      if (values[name]) {
        factors[name] = Number(values[name])
      }
    }
    try {
      const result = await api<PlanResult>("/api/kuajing/plans", {
        method: "POST",
        body: JSON.stringify({ expert_id: values.expert_id, keyword: values.keyword, values: factors }),
      })
      setPlan(result)
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "方案生成失败")
    }
  }

  async function draftScript(values: { topic: string; platform: string }): Promise<void> {
    try {
      setScript(
        await api<ScriptResult>("/api/kuajing/scripts", {
          method: "POST",
          body: JSON.stringify(values),
        }),
      )
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "脚本生成失败")
    }
  }

  async function renderClip(): Promise<void> {
    if (!script || script.refused || !script.hook) {
      message.warning("请先生成脚本")
      return
    }
    try {
      await api("/api/kuajing/media", {
        method: "POST",
        body: JSON.stringify({ topic: script.hook, platform: "TikTok", expert_id: experts[0]?.id ?? "" }),
      })
      message.success("样片已入库")
      await loadUsage()
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "样片生成失败")
    }
  }

  async function draftComments(values: { comments: string }): Promise<void> {
    try {
      const result = await api<{ drafts: CommentDraft[]; sent: boolean }>("/api/kuajing/comments", {
        method: "POST",
        body: JSON.stringify({
          comments: values.comments
            .split("\n")
            .map((item) => item.trim())
            .filter(Boolean),
        }),
      })
      setDrafts(result.drafts)
      if (result.sent) {
        message.warning("回复状态异常")
      }
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "评论整理失败")
    }
  }

  async function inspect(values: { url: string }): Promise<void> {
    try {
      setSite(
        await api<{ alerts: string[]; reachable: boolean; ssl_days: number | null }>("/api/kuajing/inspect", {
          method: "POST",
          body: JSON.stringify(values),
        }),
      )
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "巡检失败")
    }
  }

  async function writeArticles(values: { keyword: string; count?: string }): Promise<void> {
    try {
      const result = await api<{ drafts: { title: string; body: string; status: string }[] }>("/api/kuajing/drafts", {
        method: "POST",
        body: JSON.stringify({ keyword: values.keyword, count: values.count ? Number(values.count) : 3 }),
      })
      setArticles(result.drafts)
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "草稿生成失败")
    }
  }

  return (
    <Tabs
      items={[
        {
          key: "radar",
          label: "爆款雷达",
          children: (
            <Space direction="vertical" size={16} style={{ width: "100%" }}>
              <Card title="跟踪卡">
                <Form layout="inline" onFinish={(values: { keyword: string; category?: string }) => void createCard(values)}>
                  <Form.Item name="keyword" rules={[{ required: true, message: "请填写关键词" }]}>
                    <Input aria-label="跟踪关键词" placeholder="例如 portable blender" />
                  </Form.Item>
                  <Form.Item name="category">
                    <Input aria-label="品类" placeholder="品类，例如厨房小电" />
                  </Form.Item>
                  <Button type="primary" htmlType="submit">
                    新建跟踪卡
                  </Button>
                </Form>
                <div className="session-list" style={{ marginTop: 12 }}>
                  {cards.length === 0 ? <Typography.Text type="secondary">还没有跟踪卡</Typography.Text> : null}
                  {cards.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      className={item.id === cardId ? "session-item is-active" : "session-item"}
                      onClick={() => setCardId(item.id)}
                    >
                      {item.keyword}
                      {item.category ? ` · ${item.category}` : ""}
                    </button>
                  ))}
                </div>
              </Card>
              <Card title="导入周报数据">
                <Form layout="vertical" onFinish={(values: { csv: string }) => void importCsv(values)}>
                  <Form.Item name="csv" rules={[{ required: true, message: "请粘贴 CSV" }]}>
                    <Input.TextArea aria-label="周报数据" rows={6} placeholder={CSV_HINT} />
                  </Form.Item>
                  <Button type="primary" htmlType="submit">
                    生成周报
                  </Button>
                </Form>
                {alerts.length ? (
                  <Alert style={{ marginTop: 16 }} type="warning" showIcon message={`周环比超过 50%：${alerts.join("、")}`} />
                ) : null}
                {report ? (
                  <div style={{ marginTop: 16 }}>
                    <Typography.Paragraph>{report.keyword}</Typography.Paragraph>
                    {report.dimensions.map((item) => (
                      <Typography.Paragraph key={item.dimension}>
                        {item.dimension}：{item.missing ? <Tag color="gold">{item.note}</Tag> : item.value}
                      </Typography.Paragraph>
                    ))}
                    {report.disclaimer ? <Alert type="info" showIcon message={report.disclaimer} /> : null}
                  </div>
                ) : null}
              </Card>
            </Space>
          ),
        },
        {
          key: "follow",
          label: "合规跟款",
          children: (
            <Card title="合规跟款">
              <Form layout="vertical" onFinish={(values) => void analyze(values)}>
                <Form.Item name="text" label="商品描述" rules={[{ required: true, message: "请描述跟款需求" }]}>
                  <Input.TextArea aria-label="跟款需求" rows={3} placeholder="描述想做的差异化，不要要求复制商标或标识" />
                </Form.Item>
                <Form.Item name="price" label="售价">
                  <Input aria-label="售价" placeholder="例如 19.9" />
                </Form.Item>
                <Form.Item name="reviews" label="评论，一行一条">
                  <Input.TextArea aria-label="评论" rows={4} placeholder={"噪音太大\n不好清洗"} />
                </Form.Item>
                <Button type="primary" htmlType="submit">
                  生成方案
                </Button>
              </Form>
              {follow?.refused ? <Alert style={{ marginTop: 16 }} type="error" showIcon message={follow.message} /> : null}
              {follow && !follow.refused ? (
                <Space direction="vertical" style={{ marginTop: 16, width: "100%" }}>
                  <Alert type="warning" showIcon message={follow.risk_notice} />
                  <Typography.Paragraph>卖点：{(follow.selling_points ?? []).join("；")}</Typography.Paragraph>
                  <Typography.Paragraph>痛点：{(follow.pains ?? []).join("；") || "还没有评论"}</Typography.Paragraph>
                  <Typography.Paragraph>{follow.traffic}</Typography.Paragraph>
                  {(follow.directions ?? []).map((item) => (
                    <Card key={item.name} size="small" title={item.name}>
                      <div>人群：{item.audience}</div>
                      <div>价格带：{item.price_band}</div>
                      <div>验证：{item.check}</div>
                    </Card>
                  ))}
                </Space>
              ) : null}
            </Card>
          ),
        },
        {
          key: "plan",
          label: "预测与方案",
          children: (
            <Card title="爆款预测">
              <Form layout="vertical" onFinish={(values) => void predict(values)}>
                <Form.Item name="expert_id" label="专家" rules={[{ required: true, message: "请选择专家" }]}>
                  <Select
                    aria-label="方案专家"
                    options={experts.map((item) => ({ value: item.id, label: item.name }))}
                    placeholder={experts.length ? "选择专家" : "请先创建专家"}
                  />
                </Form.Item>
                <Form.Item name="keyword" label="关键词" rules={[{ required: true, message: "请填写关键词" }]}>
                  <Input aria-label="方案关键词" />
                </Form.Item>
                {FACTORS.map((name) => (
                  <Form.Item key={name} name={name} label={name}>
                    <Input aria-label={name} placeholder="0 到 100，留空视为该维度缺失" />
                  </Form.Item>
                ))}
                <Button type="primary" htmlType="submit" disabled={experts.length === 0}>
                  生成作战方案
                </Button>
              </Form>
              {plan ? (
                <div style={{ marginTop: 16 }}>
                  <Alert
                    type={plan.created ? "success" : "info"}
                    showIcon
                    message={`评分 ${plan.score.score}，阈值 ${plan.score.threshold}`}
                  />
                  <Table
                    style={{ marginTop: 12 }}
                    pagination={false}
                    rowKey="name"
                    dataSource={plan.score.factors}
                    columns={[
                      { title: "因子", dataIndex: "name" },
                      { title: "权重", dataIndex: "weight" },
                      { title: "取值", dataIndex: "value", render: (value: number | null) => value ?? "缺失" },
                      { title: "说明", dataIndex: "note" },
                    ]}
                  />
                  {plan.contents.map((item) => (
                    <Card
                      key={item.name}
                      size="small"
                      title={item.name}
                      style={{ marginTop: 12 }}
                      extra={
                        <Button type="link" onClick={() => downloadText(item.name, item.text)}>
                          下载
                        </Button>
                      }
                    >
                      <pre className="recognized-text">{item.text}</pre>
                    </Card>
                  ))}
                  {plan.reminders.length ? (
                    <Typography.Paragraph style={{ marginTop: 12 }}>
                      已写入提醒：{plan.reminders.map((item) => item.name).join("、")}
                    </Typography.Paragraph>
                  ) : null}
                </div>
              ) : null}
            </Card>
          ),
        },
        {
          key: "script",
          label: "脚本与成片",
          children: (
            <Space direction="vertical" size={16} style={{ width: "100%" }}>
              <Card title="用量">
                <Typography.Paragraph>累计用量 {usageTotal}</Typography.Paragraph>
                {usage.map((item) => (
                  <div key={item.provider}>
                    {item.provider}：{item.units}
                  </div>
                ))}
              </Card>
              <Card title="脚本">
                <Form layout="inline" onFinish={(values: { topic: string; platform: string }) => void draftScript(values)}>
                  <Form.Item name="topic" rules={[{ required: true, message: "请填写主题" }]}>
                    <Input aria-label="脚本主题" placeholder="脚本主题" />
                  </Form.Item>
                  <Form.Item name="platform" initialValue="TikTok">
                    <Select
                      aria-label="平台规格"
                      options={["TikTok", "Reels", "Shorts"].map((item) => ({ value: item, label: item }))}
                    />
                  </Form.Item>
                  <Button type="primary" htmlType="submit">
                    生成脚本
                  </Button>
                </Form>
                {script?.refused ? <Alert style={{ marginTop: 16 }} type="error" message={script.message} /> : null}
                {script && !script.refused ? (
                  <div style={{ marginTop: 16 }}>
                    <Typography.Paragraph>钩子：{script.hook}</Typography.Paragraph>
                    <Typography.Paragraph>分镜：{(script.shots ?? []).join("、")}</Typography.Paragraph>
                    <Typography.Paragraph>口播：{script.voice}</Typography.Paragraph>
                    <Typography.Paragraph>字幕：{script.captions}</Typography.Paragraph>
                    <Typography.Paragraph>音乐：{script.bgm}</Typography.Paragraph>
                    <Alert type="info" showIcon message={script.disclaimer} />
                    <Button style={{ marginTop: 12 }} onClick={() => void renderClip()}>
                      生成样片
                    </Button>
                  </div>
                ) : null}
              </Card>
            </Space>
          ),
        },
        {
          key: "comments",
          label: "评论回复",
          children: (
            <Card title="评论草稿">
              <Alert type="info" showIcon message="回复只生成草稿，不会自动发给粉丝。" style={{ marginBottom: 16 }} />
              <Form layout="vertical" onFinish={(values: { comments: string }) => void draftComments(values)}>
                <Form.Item name="comments" rules={[{ required: true, message: "请粘贴评论" }]}>
                  <Input.TextArea aria-label="评论列表" rows={5} placeholder={"一行一条\n这个很好用\n质量太差了"} />
                </Form.Item>
                <Button type="primary" htmlType="submit">
                  整理草稿
                </Button>
              </Form>
              <Table
                style={{ marginTop: 16 }}
                pagination={false}
                rowKey="comment"
                dataSource={drafts}
                locale={{ emptyText: "还没有草稿" }}
                columns={[
                  { title: "评论", dataIndex: "comment" },
                  { title: "情感", dataIndex: "sentiment" },
                  { title: "草稿", dataIndex: "draft" },
                  {
                    title: "发送",
                    dataIndex: "sent",
                    render: (sent: boolean) => (sent ? "已发送" : "待人工确认"),
                  },
                ]}
              />
            </Card>
          ),
        },
        {
          key: "site",
          label: "独立站",
          children: (
            <Space direction="vertical" size={16} style={{ width: "100%" }}>
              <Alert type="info" showIcon message="不做支付对接，也不做广告账户代运营。巡检和文章都要人工确认后才对外发布。" />
              <Card title="站点巡检">
                <Form layout="inline" onFinish={(values: { url: string }) => void inspect(values)}>
                  <Form.Item name="url" rules={[{ required: true, message: "请填写站点地址" }]}>
                    <Input aria-label="站点地址" placeholder="https://shop.example" style={{ width: 320 }} />
                  </Form.Item>
                  <Button type="primary" htmlType="submit">
                    开始巡检
                  </Button>
                </Form>
                {site ? (
                  <Alert
                    style={{ marginTop: 16 }}
                    type={site.alerts.length ? "warning" : "success"}
                    showIcon
                    message={site.alerts.length ? site.alerts.join("；") : "没有发现告警"}
                  />
                ) : null}
              </Card>
              <Card title="SEO 草稿">
                <Form layout="inline" onFinish={(values: { keyword: string; count?: string }) => void writeArticles(values)}>
                  <Form.Item name="keyword" rules={[{ required: true, message: "请填写关键词" }]}>
                    <Input aria-label="文章关键词" placeholder="关键词" />
                  </Form.Item>
                  <Form.Item name="count">
                    <Input aria-label="草稿数量" placeholder="数量 1-12" />
                  </Form.Item>
                  <Button htmlType="submit">生成草稿</Button>
                </Form>
                {articles.map((item) => (
                  <Card key={item.title} size="small" title={item.title} style={{ marginTop: 12 }} extra={<Tag>{item.status}</Tag>}>
                    {item.body}
                  </Card>
                ))}
              </Card>
            </Space>
          ),
        },
      ]}
    />
  )
}

function downloadText(name: string, text: string): void {
  const blob = new Blob([text], { type: "text/markdown;charset=utf-8" })
  const url = URL.createObjectURL(blob)
  const link = document.createElement("a")
  link.href = url
  link.download = name
  link.click()
  URL.revokeObjectURL(url)
}
