/** 外贸工作台：单证、报价、汇率、编码、跟单和邮件。不做报关、退税和订舱。 */

import { UploadOutlined } from "@ant-design/icons"
import { Alert, App, Button, Card, Checkbox, Form, Input, Select, Space, Table, Tabs, Tag, Upload } from "antd"
import { useState } from "react"

import { ApiError, api } from "../api"
import type { DocFinding } from "../types"

const DISCLAIMER = "本结果由 AI 生成，仅供参考，正式对外单据以人工复核为准"
const BOUNDARY = "本模块不做报关申报、退税核算和物流订舱。"
const KINDS = [
  { kind: "lc", label: "信用证" },
  { kind: "invoice", label: "商业发票" },
  { kind: "packing", label: "装箱单" },
  { kind: "bl", label: "提单" },
  { kind: "origin", label: "产地证" },
  { kind: "insurance", label: "保险单" },
] as const
const DOC_NAMES = KINDS.map((item) => item.label)
const TERMS = ["EXW", "FCA", "CPT", "CIP", "DAP", "DPU", "DDP", "FAS", "FOB", "CFR", "CIF"]

interface SourceText {
  kind: string
  name: string
  text: string
}

interface CheckResult {
  findings: DocFinding[]
  disclaimer: string
  sources?: SourceText[]
}

interface QuoteResult {
  allowed: boolean
  over?: boolean
  warning?: string
  approval_id?: string
  price: number
  floor: number
  disclaimer?: string
}

interface RateBoard {
  note?: string
  sample?: boolean
  rates?: { code?: string; middle?: number }[]
}

interface FollowStep {
  name: string
  done: boolean
  note: string
}

type Kind = (typeof KINDS)[number]["kind"]

export function TradePage() {
  const { message } = App.useApp()
  const [texts, setTexts] = useState<Record<string, string>>({})
  const [files, setFiles] = useState<Record<string, File | undefined>>({})
  const [findings, setFindings] = useState<DocFinding[]>([])
  const [sources, setSources] = useState<SourceText[]>([])
  const [quote, setQuote] = useState<QuoteResult | null>(null)
  const [rates, setRates] = useState<RateBoard | null>(null)
  const [hsItems, setHsItems] = useState<{ code: string; name: string }[]>([])
  const [hsMessage, setHsMessage] = useState("")
  const [termText, setTermText] = useState("")
  const [steps, setSteps] = useState<FollowStep[]>([])
  const [pending, setPending] = useState<string[]>([])
  const [mail, setMail] = useState<{ subject: string; body: string; boundary: string } | null>(null)

  async function check(): Promise<void> {
    const pasted = KINDS.flatMap((item) => {
      const text = (texts[item.kind] ?? "").trim()
      return text ? [{ kind: item.kind, name: item.label, text }] : []
    })
    const uploads = KINDS.flatMap((item) => {
      const file = files[item.kind]
      return file ? [{ kind: item.kind, file }] : []
    })
    if (pasted.length === 0 && uploads.length === 0) {
      message.warning("请至少粘贴一份单证，或上传 PDF、Word、TXT、图片")
      return
    }
    try {
      const result = uploads.length
        ? await api<CheckResult>("/api/trade/doc-check", { method: "POST", body: formData(pasted, uploads) })
        : await api<CheckResult>("/api/trade/doc-check", {
            method: "POST",
            body: JSON.stringify({ documents: pasted }),
          })
      setFindings(result.findings)
      setSources(result.sources ?? [])
      message.success(result.findings.length ? `发现 ${result.findings.length} 处差异` : "没有发现差异")
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "勾稽失败")
    }
  }

  async function quoteCheck(values: { price: string; floor?: string; note?: string }): Promise<void> {
    const price = Number(values.price)
    const floor = values.floor ? Number(values.floor) : undefined
    try {
      const result = await api<QuoteResult>("/api/trade/quote", {
        method: "POST",
        body: JSON.stringify({
          price,
          floor: Number.isFinite(floor) ? floor : null,
          texts: values.note ? [values.note] : [],
        }),
      })
      setQuote(result)
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "报价核对失败")
    }
  }

  async function loadRates(): Promise<void> {
    try {
      setRates(await api<RateBoard>("/api/trade/fx"))
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "汇率读取失败")
    }
  }

  async function searchHs(values: { query: string }): Promise<void> {
    try {
      const result = await api<{ items: { code: string; name: string }[]; message: string }>(
        `/api/trade/hs?query=${encodeURIComponent(values.query.trim())}`,
      )
      setHsItems(result.items)
      setHsMessage(result.message)
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "编码查询失败")
    }
  }

  async function searchTerm(term: string): Promise<void> {
    try {
      const result = await api<{ summary: string }>(`/api/trade/incoterms?term=${encodeURIComponent(term)}`)
      setTermText(result.summary)
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "术语查询失败")
    }
  }

  async function buildFollow(values: {
    order_no: string
    buyer: string
    ship_date?: string
    payment?: string
    documents?: string[]
  }): Promise<void> {
    try {
      const result = await api<{ steps: FollowStep[]; pending: string[] }>("/api/trade/follow-up", {
        method: "POST",
        body: JSON.stringify(values),
      })
      setSteps(result.steps)
      setPending(result.pending)
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "跟单清单生成失败")
    }
  }

  async function buildMail(values: { kind: string; buyer: string; facts: string }): Promise<void> {
    try {
      setMail(await api<{ subject: string; body: string; boundary: string }>("/api/trade/mail", {
        method: "POST",
        body: JSON.stringify(values),
      }))
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "邮件草稿生成失败")
    }
  }

  return (
    <Tabs
      items={[
        {
          key: "docs",
          label: "单证审核",
          children: (
            <Card title="单证审核">
              <Alert type="info" showIcon message={BOUNDARY} style={{ marginBottom: 16 }} />
              <div className="doc-grid">
                {KINDS.map((item) => (
                  <section key={item.kind}>
                    <div className="doc-label">{item.label}</div>
                    <Upload
                      accept=".pdf,.docx,.md,.txt,.png,.jpg,.jpeg,.bmp,.tif,.tiff,.webp"
                      maxCount={1}
                      beforeUpload={(file) => {
                        setFiles((current) => ({ ...current, [item.kind]: file }))
                        return false
                      }}
                      onRemove={() => {
                        setFiles((current) => ({ ...current, [item.kind]: undefined }))
                      }}
                    >
                      <Button icon={<UploadOutlined />}>上传文件或图片</Button>
                    </Upload>
                    <Input.TextArea
                      aria-label={`${item.label}文本`}
                      style={{ marginTop: 8 }}
                      rows={4}
                      placeholder={`也可以直接粘贴${item.label}文字`}
                      value={texts[item.kind]}
                      onChange={(event) => setTexts((current) => ({ ...current, [item.kind]: event.target.value }))}
                    />
                  </section>
                ))}
              </div>
              <Button type="primary" style={{ marginTop: 16 }} onClick={() => void check()}>
                开始勾稽
              </Button>
              <Alert type="warning" showIcon message={DISCLAIMER} style={{ margin: "16px 0" }} />
              {sources.map((item) => (
                <Card key={`${item.kind}-${item.name}`} size="small" title={`识别结果：${labelOf(item.kind)}`} style={{ marginBottom: 12 }}>
                  <pre className="recognized-text">{item.text}</pre>
                </Card>
              ))}
              <Table
                rowKey={(item) => `${item.code}-${item.source}-${item.message}`}
                dataSource={findings}
                pagination={false}
                locale={{ emptyText: "还没有差异清单" }}
                columns={[
                  {
                    title: "级别",
                    dataIndex: "severity",
                    render: (severity: string) => (
                      <Tag color={severity === "reject" ? "red" : "gold"}>
                        {severity === "reject" ? "拒绝性不符点" : "提醒"}
                      </Tag>
                    ),
                  },
                  { title: "来源", dataIndex: "source" },
                  { title: "依据", dataIndex: "clause" },
                  { title: "差异", dataIndex: "message" },
                  { title: "复核建议", dataIndex: "suggestion" },
                ]}
              />
            </Card>
          ),
        },
        {
          key: "quote",
          label: "报价",
          children: (
            <Card title="报价助手">
              <Form layout="vertical" onFinish={(values) => void quoteCheck(values)}>
                <Form.Item label="本次报价" name="price" rules={[{ required: true, message: "请填写报价" }]}>
                  <Input aria-label="本次报价" placeholder="例如 12.5" />
                </Form.Item>
                <Form.Item label="底线" name="floor">
                  <Input aria-label="报价底线" placeholder="留空则从下方资料读取「报价底线：数字」" />
                </Form.Item>
                <Form.Item label="底线资料" name="note">
                  <Input.TextArea aria-label="底线资料" rows={3} placeholder="报价底线：12.8" />
                </Form.Item>
                <Button type="primary" htmlType="submit">
                  核对是否越线
                </Button>
              </Form>
              {quote ? (
                <Alert
                  style={{ marginTop: 16 }}
                  type={quote.over || quote.allowed === false ? "error" : "success"}
                  showIcon
                  message={quote.over || quote.allowed === false ? quote.warning || "已越线，需人工确认" : "未越线"}
                  description={
                    quote.over || quote.allowed === false
                      ? `报价 ${quote.price}，底线 ${quote.floor}。审批单 ${quote.approval_id ?? ""}`
                      : `报价 ${quote.price}，底线 ${quote.floor}`
                  }
                />
              ) : null}
            </Card>
          ),
        },
        {
          key: "fx",
          label: "汇率",
          children: (
            <Card title="汇率中间价">
              <Button type="primary" onClick={() => void loadRates()}>
                刷新牌价
              </Button>
              {rates ? (
                <div style={{ marginTop: 16 }}>
                  <Alert type={rates.sample ? "warning" : "info"} showIcon message={rates.note || "中间价"} />
                  <Table
                    style={{ marginTop: 12 }}
                    pagination={false}
                    rowKey={(item) => String(item.code)}
                    dataSource={rates.rates ?? []}
                    locale={{ emptyText: "没有牌价" }}
                    columns={[
                      { title: "币种", dataIndex: "code" },
                      { title: "中间价", dataIndex: "middle" },
                    ]}
                  />
                </div>
              ) : null}
            </Card>
          ),
        },
        {
          key: "ref",
          label: "编码与术语",
          children: (
            <Space direction="vertical" size={16} style={{ width: "100%" }}>
              <Card title="HS 编码">
                <Form layout="inline" onFinish={(values: { query: string }) => void searchHs(values)}>
                  <Form.Item name="query" rules={[{ required: true, message: "请输入商品名称或编码" }]}>
                    <Input aria-label="编码查询" placeholder="例如 搅拌机" />
                  </Form.Item>
                  <Button type="primary" htmlType="submit">
                    查询
                  </Button>
                </Form>
                {hsMessage ? <Alert style={{ marginTop: 16 }} type="warning" showIcon message={hsMessage} /> : null}
                <Table
                  style={{ marginTop: 12 }}
                  pagination={false}
                  rowKey="code"
                  dataSource={hsItems}
                  locale={{ emptyText: "还没有查询结果" }}
                  columns={[
                    { title: "编码", dataIndex: "code" },
                    { title: "名称", dataIndex: "name" },
                  ]}
                />
              </Card>
              <Card title="贸易术语">
                <Select
                  aria-label="贸易术语"
                  style={{ width: 220 }}
                  placeholder="选择 Incoterms 2020"
                  options={TERMS.map((item) => ({ value: item, label: item }))}
                  onChange={(value) => void searchTerm(value)}
                />
                {termText ? <Alert style={{ marginTop: 16 }} type="info" showIcon message={termText} /> : null}
              </Card>
            </Space>
          ),
        },
        {
          key: "follow",
          label: "跟单",
          children: (
            <Card title="跟单清单">
              <Alert type="info" showIcon message={BOUNDARY} style={{ marginBottom: 16 }} />
              <Form layout="vertical" onFinish={(values) => void buildFollow(values)}>
                <Form.Item label="订单号" name="order_no" rules={[{ required: true, message: "请填写订单号" }]}>
                  <Input aria-label="订单号" />
                </Form.Item>
                <Form.Item label="客户" name="buyer" rules={[{ required: true, message: "请填写客户名称" }]}>
                  <Input aria-label="客户名称" />
                </Form.Item>
                <Form.Item label="装运日" name="ship_date">
                  <Input aria-label="装运日" placeholder="2026-12-01" />
                </Form.Item>
                <Form.Item label="收款进度" name="payment">
                  <Input aria-label="收款进度" placeholder="例如 已收 30% 定金" />
                </Form.Item>
                <Form.Item label="已备单证" name="documents">
                  <Checkbox.Group options={DOC_NAMES} />
                </Form.Item>
                <Button type="primary" htmlType="submit">
                  生成清单
                </Button>
              </Form>
              {steps.length ? (
                <Table
                  style={{ marginTop: 16 }}
                  pagination={false}
                  rowKey="name"
                  dataSource={steps}
                  columns={[
                    {
                      title: "环节",
                      dataIndex: "name",
                    },
                    {
                      title: "状态",
                      dataIndex: "done",
                      render: (done: boolean) => <Tag color={done ? "green" : "gold"}>{done ? "已齐" : "未齐"}</Tag>,
                    },
                    { title: "说明", dataIndex: "note" },
                  ]}
                />
              ) : null}
              {pending.length ? (
                <Alert style={{ marginTop: 12 }} type="warning" showIcon message={`待办：${pending.join("、")}`} />
              ) : null}
            </Card>
          ),
        },
        {
          key: "mail",
          label: "商务邮件",
          children: (
            <Card title="邮件草稿">
              <Form layout="vertical" onFinish={(values) => void buildMail(values)}>
                <Form.Item label="类型" name="kind" rules={[{ required: true, message: "请选择邮件类型" }]}>
                  <Select
                    aria-label="邮件类型"
                    options={["开发信", "催款函", "索赔函"].map((item) => ({ value: item, label: item }))}
                  />
                </Form.Item>
                <Form.Item label="客户" name="buyer" rules={[{ required: true, message: "请填写客户名称" }]}>
                  <Input aria-label="邮件客户" />
                </Form.Item>
                <Form.Item label="事实" name="facts" rules={[{ required: true, message: "请填写要写进邮件的事实" }]}>
                  <Input.TextArea aria-label="邮件事实" rows={4} placeholder="只写已经发生的事实，不要编造金额" />
                </Form.Item>
                <Button type="primary" htmlType="submit">
                  生成草稿
                </Button>
              </Form>
              {mail ? (
                <Card size="small" title={mail.subject} style={{ marginTop: 16 }}>
                  <pre className="recognized-text">{mail.body}</pre>
                  <Alert type="warning" showIcon message={mail.boundary} />
                </Card>
              ) : null}
            </Card>
          ),
        },
      ]}
    />
  )
}

function labelOf(kind: string): string {
  return KINDS.find((item) => item.kind === kind)?.label ?? kind
}

function formData(
  pasted: { kind: Kind; name: string; text: string }[],
  uploads: { kind: Kind; file: File }[],
): FormData {
  const body = new FormData()
  for (const item of pasted) {
    body.append("text", item.text)
    body.append("text_kind", item.kind)
    body.append("text_name", item.name)
  }
  for (const item of uploads) {
    body.append("file", item.file, `${item.kind}-${item.file.name}`)
  }
  return body
}
