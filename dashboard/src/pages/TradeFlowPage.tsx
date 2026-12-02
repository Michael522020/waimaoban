/** 外贸全流程工作台：开发信、询盘、订单跟单、客诉闭环。 */

import { ReloadOutlined, SendOutlined, WarningOutlined } from "@ant-design/icons"
import {
  Alert,
  App,
  Button,
  Card,
  Checkbox,
  Col,
  Drawer,
  Form,
  Input,
  InputNumber,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tabs,
  Tag,
  Timeline,
} from "antd"
import type { TableColumnsType } from "antd"
import { useEffect, useMemo, useState } from "react"

import { ApiError, api, getToken, notifyUnauthorized } from "../api"

/** 支持的时区（与后端时区偏移表一致）。 */
const TIMEZONES = [
  { value: "UTC", label: "协调世界时（UTC）" },
  { value: "Asia/Shanghai", label: "中国标准时间（Asia/Shanghai）" },
  { value: "Asia/Hong_Kong", label: "香港时间（Asia/Hong_Kong）" },
  { value: "Asia/Singapore", label: "新加坡时间（Asia/Singapore）" },
  { value: "Asia/Tokyo", label: "日本时间（Asia/Tokyo）" },
  { value: "Asia/Dubai", label: "迪拜时间（Asia/Dubai）" },
  { value: "Europe/London", label: "英国时间（Europe/London）" },
  { value: "Europe/Berlin", label: "德国时间（Europe/Berlin）" },
  { value: "Europe/Paris", label: "法国时间（Europe/Paris）" },
  { value: "Europe/Madrid", label: "西班牙时间（Europe/Madrid）" },
  { value: "Europe/Moscow", label: "莫斯科时间（Europe/Moscow）" },
  { value: "America/New_York", label: "美东时间（America/New_York）" },
  { value: "America/Chicago", label: "美中时间（America/Chicago）" },
  { value: "America/Denver", label: "山地时间（America/Denver）" },
  { value: "America/Los_Angeles", label: "美西时间（America/Los_Angeles）" },
  { value: "America/Sao_Paulo", label: "巴西时间（America/Sao_Paulo）" },
  { value: "Australia/Sydney", label: "悉尼时间（Australia/Sydney）" },
]

const LANGUAGES = [
  { value: "en", label: "英语" },
  { value: "es", label: "西班牙语" },
  { value: "fr", label: "法语" },
  { value: "de", label: "德语" },
  { value: "ja", label: "日语" },
  { value: "ar", label: "阿拉伯语" },
]

/** 邮件序列每一步的角度。 */
const ANGLES = ["价值点", "客户案例", "新品推送", "最后触达"]

/** 模板可用的占位符。 */
const PLACEHOLDERS = ["{{company}}", "{{contact_name}}", "{{country}}", "{{pain_point}}", "{{product}}"]

const COMPLAINT_CATEGORIES = ["品质", "物流", "错发漏发", "描述不符", "其他"]

/** 询盘类型与展示颜色。 */
const INQUIRY_TYPES: Record<string, { label: string; color: string }> = {
  real_purchase: { label: "真实采购", color: "green" },
  price_compare: { label: "比价", color: "blue" },
  sample_seeker: { label: "套样", color: "orange" },
  spam: { label: "垃圾", color: "red" },
  unknown: { label: "待判断", color: "default" },
}

/** 发送失败码对应的中文说明。 */
const SEND_ERRORS: Record<string, string> = {
  devmail_not_confirmed: "开发信未经人工确认，后端拒绝发送",
  devmail_placeholder_missing: "开发信仍有未填写的占位符，后端拒绝发送",
  devmail_contact_limit: "该联系人的发送次数已达上限，后端拒绝发送",
  devmail_daily_limit: "今日发送量已达上限，后端拒绝发送",
}

interface DevmailContact {
  id: string
  company: string
  contact_name: string
  country: string
  timezone: string
  email: string
  language: string
  notes: string
  created_at: string
}

interface DevmailSequence {
  id: string
  name: string
  status: string
  created_at: string
}

interface DevmailDraft {
  subject: string
  body: string
  language: string
  placeholders: string[]
  missing_fields: string[]
  risk_flags: string[]
  blocked: boolean
  suggested_send_at: string
  schedule_note: string
  note: string
}

interface DevmailStats {
  total: number
  delivered: number
  opened: number
  clicked: number
  replied: number
  bounced: number
  open_rate: number
  reply_rate: number
  bounce_rate: number
  advice: string[]
}

interface SequenceStep {
  day_offset: number
  angle: string
}

interface InquiryRow {
  id: string
  source: string
  channel: string
  company: string
  contact_name: string
  country: string
  subject: string
  inquiry_type: string
  type_label: string
  type_reason: string
  type_confidence: number
  salesperson: string
  status: string
  customer_id: string
  background_missing: string[]
  first_seen_at: string
  responded_at: string
  created_at: string
}

interface InquiryCreateResult {
  id: string
  inquiry_type: string
  type_label: string
  type_reason: string
  type_confidence: number
}

interface BackgroundResult {
  summary: string
  missing: string[]
  note: string
}

interface ReplyDraftResult {
  company: string
  inquiry_type: string
  type_label: string
  questions: string[]
  next_step: string
  note: string
  grade: string
  grade_reason: string
}

interface OrderRow {
  id: string
  order_no: string
  product: string
  amount: string
  currency: string
  stage: string
  payment_status: string
  delivery_date: string
  notes: string
  created_at: string
}

interface Milestone {
  key: string
  label: string
  status: string
  completed_at: string
  note: string
}

interface OrderDetail extends OrderRow {
  milestones: Milestone[]
}

interface ComplaintRow {
  id: string
  title: string
  category: string
  impact: string
  status: string
  resolution: string
  order_id: string
  created_at: string
  closed_at: string
}

interface ComplaintPlan {
  summary: string
  steps: string[]
  candidates: { resolution: string; description: string }[]
  note: string
  reply_draft: string
}

interface ReleaseOutcome {
  released: boolean
  message: string
  blockers: string[]
}

export function TradeFlowPage() {
  return (
    <Tabs
      items={[
        { key: "devmail", label: "开发信", children: <DevmailTab /> },
        { key: "inquiry", label: "询盘", children: <InquiryTab /> },
        { key: "order", label: "订单与跟单", children: <OrderTab /> },
        { key: "complaint", label: "客诉", children: <ComplaintTab /> },
      ]}
    />
  )
}

function DevmailTab() {
  const { message, modal } = App.useApp()
  const [contacts, setContacts] = useState<DevmailContact[]>([])
  const [sequences, setSequences] = useState<DevmailSequence[]>([])
  const [stats, setStats] = useState<DevmailStats | null>(null)
  const [draft, setDraft] = useState<DevmailDraft | null>(null)
  const [sendError, setSendError] = useState<{ code: string; text: string } | null>(null)
  const [steps, setSteps] = useState<SequenceStep[]>([
    { day_offset: 0, angle: "价值点" },
    { day_offset: 3, angle: "客户案例" },
    { day_offset: 7, angle: "新品推送" },
  ])
  const [draftRequest, setDraftRequest] = useState<{
    contact_id: string
    subject_template: string
    body_template: string
    language: string
    values: Record<string, string>
  } | null>(null)

  async function loadContacts(): Promise<void> {
    try {
      const result = await api<{ contacts: DevmailContact[] }>("/api/trade/devmail/contacts")
      setContacts(result.contacts)
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "联系人列表读取失败")
    }
  }

  async function loadSequences(): Promise<void> {
    try {
      const result = await api<{ sequences: DevmailSequence[] }>("/api/trade/devmail/sequences")
      setSequences(result.sequences)
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "邮件序列读取失败")
    }
  }

  async function loadStats(): Promise<void> {
    try {
      setStats(await api<DevmailStats>("/api/trade/devmail/stats"))
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "开发信效果读取失败")
    }
  }

  useEffect(() => {
    void loadContacts()
    void loadSequences()
    void loadStats()
  }, [])

  async function createContact(values: {
    company: string
    contact_name?: string
    country?: string
    timezone?: string
    email: string
    language?: string
  }): Promise<void> {
    try {
      await api<{ id: string; company: string }>("/api/trade/devmail/contacts", {
        method: "POST",
        body: JSON.stringify({
          company: values.company,
          contact_name: values.contact_name ?? "",
          country: values.country ?? "",
          timezone: values.timezone ?? "UTC",
          email: values.email,
          language: values.language ?? "en",
        }),
      })
      message.success("联系人已创建")
      await loadContacts()
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "联系人创建失败")
    }
  }

  async function createSequence(values: { name: string; contact_ids?: string[] }): Promise<void> {
    try {
      await api<{ id: string; name: string }>("/api/trade/devmail/sequences", {
        method: "POST",
        body: JSON.stringify({
          name: values.name,
          contact_ids: values.contact_ids ?? [],
          steps: steps.map((step) => ({ day_offset: step.day_offset, angle: step.angle })),
        }),
      })
      message.success("邮件序列已创建")
      await loadSequences()
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "邮件序列创建失败")
    }
  }

  async function generateDraft(values: {
    contact_id: string
    subject_template: string
    body_template: string
    pain_point?: string
    product?: string
  }): Promise<void> {
    const contact = contacts.find((item) => item.id === values.contact_id)
    const extra: Record<string, string> = {}
    if (values.pain_point?.trim()) {
      extra.pain_point = values.pain_point.trim()
    }
    if (values.product?.trim()) {
      extra.product = values.product.trim()
    }
    if (contact?.email) {
      extra.email = contact.email
    }
    try {
      const result = await api<DevmailDraft>("/api/trade/devmail/drafts", {
        method: "POST",
        body: JSON.stringify({
          contact_id: values.contact_id,
          subject_template: values.subject_template,
          body_template: values.body_template,
          language: contact?.language || "en",
          values: extra,
        }),
      })
      setDraft(result)
      setSendError(null)
      setDraftRequest({
        contact_id: values.contact_id,
        subject_template: values.subject_template,
        body_template: values.body_template,
        language: result.language || contact?.language || "en",
        values: extra,
      })
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "开发信草稿生成失败")
    }
  }

  async function sendMail(): Promise<void> {
    if (!draftRequest) {
      return
    }
    try {
      await api<{ id: string; status: string; scheduled_at: string; risk_flags: string[] }>(
        "/api/trade/devmail/sends",
        {
          method: "POST",
          body: JSON.stringify({
            contact_id: draftRequest.contact_id,
            subject: draftRequest.subject_template,
            body: draftRequest.body_template,
            language: draftRequest.language,
            confirmed: true,
            values: draftRequest.values,
          }),
        },
      )
      setSendError(null)
      message.success("开发信已按客户时区排期发送")
      await loadStats()
    } catch (error) {
      const code = error instanceof ApiError ? error.code : ""
      const text = error instanceof ApiError ? error.message : "开发信发送失败"
      setSendError({ code, text })
      message.error(text)
    }
  }

  function confirmSend(): void {
    const contact = contacts.find((item) => item.id === draftRequest?.contact_id)
    modal.confirm({
      title: "确认发送开发信",
      content: `即将向 ${contact?.company ?? "该联系人"}${contact?.email ? `（${contact.email}）` : ""} 发送开发信，发送后不可撤回。请确认内容已复核。`,
      okText: "确认发送",
      cancelText: "再检查一下",
      onOk: () => sendMail(),
    })
  }

  function resizeSteps(count: number): void {
    setSteps((current) => {
      const next = [...current]
      while (next.length < count) {
        const last = next[next.length - 1]
        next.push({ day_offset: (last?.day_offset ?? -3) + 3, angle: "价值点" })
      }
      return next.slice(0, count)
    })
  }

  const contactColumns: TableColumnsType<DevmailContact> = [
    { title: "公司", dataIndex: "company" },
    { title: "联系人", dataIndex: "contact_name", render: (value: string) => value || "未填写" },
    { title: "国家", dataIndex: "country", render: (value: string) => value || "未填写" },
    { title: "时区", dataIndex: "timezone", render: (value: string) => value || "UTC" },
    { title: "邮箱", dataIndex: "email" },
  ]

  const sequenceColumns: TableColumnsType<DevmailSequence> = [
    { title: "名称", dataIndex: "name" },
    {
      title: "状态",
      dataIndex: "status",
      render: (value: string) => <Tag color={value === "active" ? "green" : "default"}>{value === "active" ? "进行中" : value}</Tag>,
    },
  ]

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
      <Card title="开发信效果看板">
        <Button icon={<ReloadOutlined />} onClick={() => void loadStats()}>
          刷新效果数据
        </Button>
        {stats ? (
          <div style={{ marginTop: 16 }}>
            <Row gutter={16}>
              <Col xs={12} md={6}>
                <Statistic title="累计发送" value={stats.total} suffix="封" />
              </Col>
              <Col xs={12} md={6}>
                <Statistic title="打开率" value={stats.open_rate} precision={1} suffix="%" />
              </Col>
              <Col xs={12} md={6}>
                <Statistic title="回复率" value={stats.reply_rate} precision={1} suffix="%" />
              </Col>
              <Col xs={12} md={6}>
                <Statistic title="退信率" value={stats.bounce_rate} precision={1} suffix="%" />
              </Col>
            </Row>
            {stats.advice?.length ? (
              <Alert
                style={{ marginTop: 16 }}
                type="info"
                showIcon
                message="改进建议"
                description={
                  <ul style={{ margin: 0, paddingLeft: 18 }}>
                    {(stats.advice ?? []).map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                }
              />
            ) : null}
          </div>
        ) : (
          <Alert style={{ marginTop: 16 }} type="info" showIcon message="还没有开发信效果数据" />
        )}
      </Card>

      <Card title="联系人">
        <Table
          rowKey="id"
          size="small"
          pagination={false}
          dataSource={contacts}
          locale={{ emptyText: "还没有联系人" }}
          columns={contactColumns}
        />
        <Card size="small" title="新建联系人" style={{ marginTop: 16 }}>
          <Form
            layout="vertical"
            onFinish={(values) => void createContact(values)}
          >
            <Row gutter={16}>
              <Col xs={24} md={8}>
                <Form.Item label="公司" name="company" rules={[{ required: true, message: "请填写公司名称" }]}>
                  <Input aria-label="联系人公司" />
                </Form.Item>
              </Col>
              <Col xs={24} md={8}>
                <Form.Item label="联系人" name="contact_name">
                  <Input aria-label="联系人姓名" />
                </Form.Item>
              </Col>
              <Col xs={24} md={8}>
                <Form.Item label="国家" name="country">
                  <Input aria-label="联系人国家" />
                </Form.Item>
              </Col>
            </Row>
            <Row gutter={16}>
              <Col xs={24} md={8}>
                <Form.Item label="时区" name="timezone" initialValue="UTC">
                  <Select aria-label="联系人时区" options={TIMEZONES} />
                </Form.Item>
              </Col>
              <Col xs={24} md={8}>
                <Form.Item label="邮箱" name="email" rules={[{ required: true, message: "请填写邮箱" }, { type: "email", message: "邮箱格式不正确" }]}>
                  <Input aria-label="联系人邮箱" />
                </Form.Item>
              </Col>
              <Col xs={24} md={8}>
                <Form.Item label="语言" name="language" initialValue="en">
                  <Select aria-label="联系人语言" options={LANGUAGES} />
                </Form.Item>
              </Col>
            </Row>
            <Button type="primary" htmlType="submit">
              创建联系人
            </Button>
          </Form>
        </Card>
      </Card>

      <Card title="邮件序列">
        <Table
          rowKey="id"
          size="small"
          pagination={false}
          dataSource={sequences}
          locale={{ emptyText: "还没有邮件序列" }}
          columns={sequenceColumns}
        />
        <Card size="small" title="新建序列" style={{ marginTop: 16 }}>
          <Form layout="vertical" onFinish={(values) => void createSequence(values)}>
            <Form.Item label="序列名称" name="name" rules={[{ required: true, message: "请填写序列名称" }]}>
              <Input aria-label="序列名称" />
            </Form.Item>
            <Form.Item label="参与联系人" name="contact_ids">
              <Checkbox.Group
                options={(contacts ?? []).map((item) => ({
                  value: item.id,
                  label: `${item.company}${item.contact_name ? ` / ${item.contact_name}` : ""}`,
                }))}
              />
            </Form.Item>
            <Form.Item label="步骤数">
              <InputNumber
                aria-label="步骤数"
                min={1}
                max={8}
                value={steps.length}
                onChange={(value) => resizeSteps(value ?? 1)}
              />
            </Form.Item>
            {steps.map((step, index) => (
              <Row gutter={16} key={index}>
                <Col xs={12} md={8}>
                  <Form.Item label={`第 ${index + 1} 步 · 间隔天数`}>
                    <InputNumber
                      aria-label={`第 ${index + 1} 步间隔天数`}
                      min={0}
                      value={step.day_offset}
                      onChange={(value) =>
                        setSteps((current) =>
                          current.map((item, position) =>
                            position === index ? { ...item, day_offset: value ?? 0 } : item,
                          ),
                        )
                      }
                    />
                  </Form.Item>
                </Col>
                <Col xs={12} md={8}>
                  <Form.Item label={`第 ${index + 1} 步 · 角度`}>
                    <Select
                      aria-label={`第 ${index + 1} 步角度`}
                      options={ANGLES.map((item) => ({ value: item, label: item }))}
                      value={step.angle}
                      onChange={(value) =>
                        setSteps((current) =>
                          current.map((item, position) =>
                            position === index ? { ...item, angle: value } : item,
                          ),
                        )
                      }
                    />
                  </Form.Item>
                </Col>
              </Row>
            ))}
            <Button type="primary" htmlType="submit">
              创建序列
            </Button>
          </Form>
        </Card>
      </Card>

      <Card title="草稿生成">
        <Form layout="vertical" onFinish={(values) => void generateDraft(values)}>
          <Form.Item label="联系人" name="contact_id" rules={[{ required: true, message: "请选择联系人" }]}>
            <Select
              aria-label="草稿联系人"
              placeholder="选择要开发信的客户"
              options={(contacts ?? []).map((item) => ({
                value: item.id,
                label: `${item.company}${item.contact_name ? ` / ${item.contact_name}` : ""}`,
              }))}
            />
          </Form.Item>
          <Form.Item
            label="标题模板"
            name="subject_template"
            rules={[{ required: true, message: "请填写标题模板" }]}
            extra={`可用占位符：${PLACEHOLDERS.join("、")}`}
          >
            <Input aria-label="标题模板" placeholder="关于 {{product}} 的供应方案 · {{company}}" />
          </Form.Item>
          <Form.Item
            label="正文模板"
            name="body_template"
            rules={[{ required: true, message: "请填写正文模板" }]}
            extra={`可用占位符：${PLACEHOLDERS.join("、")}`}
          >
            <Input.TextArea
              aria-label="正文模板"
              rows={6}
              placeholder={`{{contact_name}} 您好，\n我们注意到 {{country}} 市场在 {{pain_point}} 上的需求，\n我们提供 {{product}}，可先寄样。`}
            />
          </Form.Item>
          <Row gutter={16}>
            <Col xs={24} md={12}>
              <Form.Item label="客户痛点（对应 {{pain_point}}）" name="pain_point">
                <Input aria-label="客户痛点" placeholder="例如：交期不稳定" />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item label="产品（对应 {{product}}）" name="product">
                <Input aria-label="推荐产品" placeholder="例如：工业级搅拌机" />
              </Form.Item>
            </Col>
          </Row>
          <Button type="primary" htmlType="submit">
            生成草稿
          </Button>
        </Form>

        {draft ? (
          <Card size="small" title="生成结果" style={{ marginTop: 16 }}>
            <Space direction="vertical" size={12} style={{ width: "100%" }}>
              {(draft.missing_fields ?? []).length ? (
                <div>
                  <div style={{ marginBottom: 8 }}>缺失占位符：</div>
                  <Space wrap>
                    {(draft.missing_fields ?? []).map((item) => (
                      <Tag key={item} color="red">
                        {`{{${item}}}`}
                      </Tag>
                    ))}
                  </Space>
                </div>
              ) : null}

              {draft.blocked ? (
                <Alert
                  type="error"
                  showIcon
                  message="存在未填写的占位符，当前不能发送"
                  description="请补全上述占位符后重新生成草稿。未填占位符的开发信一律不得发送。"
                />
              ) : (
                <Alert type="success" showIcon message="占位符已填全，可以进入发送确认" />
              )}

              {(draft.risk_flags ?? []).length ? (
                <Alert
                  type="warning"
                  showIcon
                  icon={<WarningOutlined />}
                  message="高风险措辞提示"
                  description={
                    <ul style={{ margin: 0, paddingLeft: 18 }}>
                      {(draft.risk_flags ?? []).map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  }
                />
              ) : null}

              <Alert
                type="info"
                showIcon
                message="建议发送时间与排期说明"
                description={`建议发送时间：${formatTime(draft.suggested_send_at)}。${
                  draft.schedule_note ? `排期说明：${draft.schedule_note}。` : "按客户所在时区的工作时段发送。"
                }发送前请人工复核正文。`}
              />

              {sendError ? (
                <Alert
                  type="error"
                  showIcon
                  message="发送失败"
                  description={`${SEND_ERRORS[sendError.code] ? `${SEND_ERRORS[sendError.code]}。` : ""}${sendError.text}${
                    sendError.code ? `（错误码：${sendError.code}）` : ""
                  }`}
                />
              ) : null}

              <div>
                <div style={{ fontWeight: 600, marginBottom: 4 }}>标题</div>
                <pre className="recognized-text">{draft.subject}</pre>
                <div style={{ fontWeight: 600, marginBottom: 4 }}>正文</div>
                <pre className="recognized-text">{draft.body}</pre>
              </div>

              <Space>
                <Button
                  type="primary"
                  icon={<SendOutlined />}
                  disabled={draft.blocked}
                  onClick={confirmSend}
                >
                  发送
                </Button>
                <Button onClick={() => void loadStats()}>刷新效果数据</Button>
              </Space>
            </Space>
          </Card>
        ) : null}
      </Card>
    </Space>
  )
}

function InquiryTab() {
  const { message } = App.useApp()
  const [rows, setRows] = useState<InquiryRow[]>([])
  const [background, setBackground] = useState<{ id: string; result: BackgroundResult } | null>(null)
  const [reply, setReply] = useState<{ id: string; result: ReplyDraftResult } | null>(null)
  const [busy, setBusy] = useState("")

  async function load(): Promise<void> {
    try {
      const result = await api<{ inquiries: InquiryRow[] }>("/api/trade/inquiry-flow")
      setRows(result.inquiries)
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "询盘列表读取失败")
    }
  }

  useEffect(() => {
    void load()
  }, [])

  async function createInquiry(values: {
    source?: string
    channel?: string
    company: string
    contact_name?: string
    country?: string
    subject?: string
    body?: string
  }): Promise<void> {
    try {
      const result = await api<InquiryCreateResult>("/api/trade/inquiry-flow", {
        method: "POST",
        body: JSON.stringify({
          source: values.source ?? "",
          channel: values.channel ?? "",
          company: values.company,
          contact_name: values.contact_name ?? "",
          country: values.country ?? "",
          subject: values.subject ?? "",
          body: values.body ?? "",
        }),
      })
      message.success(`询盘已登记，判定为${result.type_label}`)
      await load()
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "询盘登记失败")
    }
  }

  async function loadBackground(id: string): Promise<void> {
    setBusy(`${id}:background`)
    try {
      const result = await api<BackgroundResult>(`/api/trade/inquiry-flow/${id}/background`, {
        method: "POST",
        body: JSON.stringify({ available_dimensions: [], known_facts: {} }),
      })
      setBackground({ id, result })
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "客户背调简报生成失败")
    } finally {
      setBusy("")
    }
  }

  async function loadReply(id: string): Promise<void> {
    setBusy(`${id}:reply`)
    try {
      const result = await api<ReplyDraftResult>(`/api/trade/inquiry-flow/${id}/reply-draft`, {
        method: "POST",
        body: JSON.stringify({ questions: [] }),
      })
      setReply({ id, result })
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "回复草稿生成失败")
    } finally {
      setBusy("")
    }
  }

  async function archive(id: string): Promise<void> {
    try {
      const result = await api<{ archived: boolean; note: string }>(`/api/trade/inquiry-flow/${id}/archive`, {
        method: "POST",
      })
      message.success(result.note || "已归档，客户原始来信保留未删除")
      await load()
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "询盘归档失败")
    }
  }

  const overdue = useMemo(() => rows.filter((item) => isOverdue(item)), [rows])

  const columns: TableColumnsType<InquiryRow> = [
    { title: "来源", dataIndex: "source", render: (value: string) => value || "未填写" },
    { title: "公司", dataIndex: "company" },
    { title: "国家", dataIndex: "country", render: (value: string) => value || "未填写" },
    {
      title: "类型",
      dataIndex: "inquiry_type",
      render: (value: string) => {
        const meta = INQUIRY_TYPES[value] ?? { label: value || "待判断", color: "default" }
        return <Tag color={meta.color}>{meta.label}</Tag>
      },
    },
    {
      title: "置信度",
      dataIndex: "type_confidence",
      render: (value: number) => `${Math.round((value ?? 0) * 100)}%`,
    },
    { title: "判定理由", dataIndex: "type_reason", render: (value: string) => value || "暂无理由" },
    {
      title: "状态",
      dataIndex: "status",
      render: (value: string) => (
        <Tag color={value === "已流失" ? "default" : "blue"}>{value || "待处理"}</Tag>
      ),
    },
    {
      title: "操作",
      key: "actions",
      render: (_value: unknown, record: InquiryRow) => (
        <Space size={4} wrap>
          <Button
            size="small"
            loading={busy === `${record.id}:background`}
            onClick={() => void loadBackground(record.id)}
          >
            背调
          </Button>
          <Button
            size="small"
            loading={busy === `${record.id}:reply`}
            onClick={() => void loadReply(record.id)}
          >
            回复草稿
          </Button>
          <Button size="small" onClick={() => void archive(record.id)}>
            归档
          </Button>
        </Space>
      ),
    },
  ]

  return (
    <Card title="询盘处理">
      {(overdue ?? []).length ? (
        <Alert
          type="warning"
          showIcon
          icon={<WarningOutlined />}
          style={{ marginBottom: 16 }}
          message={`有 ${(overdue ?? []).length} 条询盘超过 24 小时未响应`}
          description={
            <ul style={{ margin: 0, paddingLeft: 18 }}>
              {(overdue ?? []).map((item) => (
                <li key={item.id}>
                  {item.company || "未填公司"}：首次收到 {formatTime(item.first_seen_at)}，仍未回复。
                </li>
              ))}
            </ul>
          }
        />
      ) : null}

      <Card size="small" title="登记询盘" style={{ marginBottom: 16 }}>
        <Form layout="vertical" onFinish={(values) => void createInquiry(values)}>
          <Row gutter={16}>
            <Col xs={24} md={8}>
              <Form.Item label="来源" name="source">
                <Input aria-label="询盘来源" placeholder="例如：阿里巴巴国际站" />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item label="渠道" name="channel">
                <Input aria-label="询盘渠道" placeholder="例如：平台邮件" />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item label="公司" name="company" rules={[{ required: true, message: "请填写客户公司" }]}>
                <Input aria-label="询盘公司" />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={16}>
            <Col xs={24} md={8}>
              <Form.Item label="联系人" name="contact_name">
                <Input aria-label="询盘联系人" />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item label="国家" name="country">
                <Input aria-label="询盘国家" />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item label="主题" name="subject">
                <Input aria-label="询盘主题" />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item label="正文" name="body">
            <Input.TextArea aria-label="询盘正文" rows={4} placeholder="粘贴客户的原始来信内容" />
          </Form.Item>
          <Button type="primary" htmlType="submit">
            登记询盘
          </Button>
        </Form>
      </Card>

      <Table
        rowKey="id"
        size="small"
        dataSource={rows}
        locale={{ emptyText: "还没有询盘记录" }}
        columns={columns}
      />

      {background ? (
        <Card size="small" title="客户背调简报" style={{ marginTop: 16 }}>
          <pre className="recognized-text">{background.result.summary}</pre>
          {background.result.missing?.length ? (
            <div style={{ marginBottom: 12 }}>
              <div style={{ marginBottom: 8 }}>数据缺失的维度（未做推测）：</div>
              <Space wrap>
                {(background.result.missing ?? []).map((item) => (
                  <Tag key={item} color="orange">
                    {item}
                  </Tag>
                ))}
              </Space>
            </div>
          ) : null}
          <Alert type="info" showIcon message={background.result.note} />
        </Card>
      ) : null}

      {reply ? (
        <Card size="small" title="询盘回复草稿" style={{ marginTop: 16 }}>
          <Space direction="vertical" size={12} style={{ width: "100%" }}>
            <div>
              <Space>
                <span>客户分级：</span>
                <Tag color={reply.result.grade === "A" ? "green" : reply.result.grade === "D" ? "red" : "blue"}>
                  {reply.result.grade} 级
                </Tag>
              </Space>
            </div>
            <div>分级理由：{reply.result.grade_reason || "信息不足"}</div>
            <div>
              <div style={{ fontWeight: 600, marginBottom: 4 }}>澄清问题清单</div>
              {(reply.result.questions ?? []).length ? (
                <ol style={{ margin: 0, paddingLeft: 20 }}>
                  {(reply.result.questions ?? []).map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ol>
              ) : (
                <div>该类型无需澄清问题，建议直接归档。</div>
              )}
            </div>
            <Alert type="info" showIcon message={`下一步建议：${reply.result.next_step}。${reply.result.note}`} />
          </Space>
        </Card>
      ) : null}
    </Card>
  )
}

function OrderTab() {
  const { message, modal } = App.useApp()
  const [rows, setRows] = useState<OrderRow[]>([])
  const [detail, setDetail] = useState<OrderDetail | null>(null)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [release, setRelease] = useState<ReleaseOutcome | null>(null)

  async function load(): Promise<void> {
    try {
      const result = await api<{ orders: OrderRow[] }>("/api/trade/orders")
      setRows(result.orders)
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "订单列表读取失败")
    }
  }

  useEffect(() => {
    void load()
  }, [])

  async function createOrder(values: {
    order_no: string
    product?: string
    amount?: string
    customer_id?: string
    delivery_date?: string
  }): Promise<void> {
    try {
      await api<{ id: string; order_no: string }>("/api/trade/orders", {
        method: "POST",
        body: JSON.stringify({
          order_no: values.order_no,
          product: values.product ?? "",
          amount: values.amount ?? "",
          customer_id: values.customer_id ?? "",
          delivery_date: values.delivery_date ?? "",
        }),
      })
      message.success("订单已创建，里程碑已铺开")
      await load()
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "订单创建失败")
    }
  }

  async function openDetail(id: string): Promise<void> {
    try {
      const result = await api<OrderDetail>(`/api/trade/orders/${id}`)
      setDetail(result)
      setDrawerOpen(true)
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "订单详情读取失败")
    }
  }

  async function completeMilestone(orderId: string, key: string): Promise<void> {
    try {
      await api<{ key: string; label: string; status: string; completed_at: string }>(
        `/api/trade/orders/${orderId}/milestones/${key}/complete`,
        { method: "POST", body: JSON.stringify({ note: "" }) },
      )
      message.success("里程碑已标记完成")
      await openDetail(orderId)
      await load()
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "里程碑更新失败")
    }
  }

  async function markPaid(orderId: string): Promise<void> {
    try {
      await api<{ id: string }>(`/api/trade/orders/${orderId}`, {
        method: "PATCH",
        body: JSON.stringify({ payment_status: "已收款" }),
      })
      message.success("付款状态已标记为已收款")
      await openDetail(orderId)
      await load()
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "付款状态更新失败")
    }
  }

  async function doRelease(orderId: string): Promise<void> {
    try {
      const result = await requestRelease(orderId)
      setRelease(result)
      if (result.released) {
        message.success(result.message || "已放单")
        await openDetail(orderId)
        await load()
      }
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "放单失败")
    }
  }

  function confirmRelease(orderId: string, orderNo: string): void {
    modal.confirm({
      title: "确认放单",
      content: `即将对订单 ${orderNo} 执行放单 / 电放。放单前系统会校验尾款到账状态，未到账将被拦截。`,
      okText: "执行放单",
      cancelText: "再检查一下",
      onOk: () => doRelease(orderId),
    })
  }

  const columns: TableColumnsType<OrderRow> = [
    { title: "订单号", dataIndex: "order_no" },
    { title: "产品", dataIndex: "product", render: (value: string) => value || "未填写" },
    {
      title: "金额",
      dataIndex: "amount",
      render: (value: string, record: OrderRow) =>
        value ? `${value} ${record.currency || ""}`.trim() : "未填写",
    },
    { title: "阶段", dataIndex: "stage" },
    {
      title: "付款状态",
      dataIndex: "payment_status",
      render: (value: string) => (
        <Tag color={value === "已收款" ? "green" : "red"}>{value || "未收款"}</Tag>
      ),
    },
    {
      title: "操作",
      key: "actions",
      render: (_value: unknown, record: OrderRow) => (
        <Space size={4} wrap>
          <Button
            size="small"
            onClick={() => {
              setRelease(null)
              void openDetail(record.id)
            }}
          >
            详情
          </Button>
          <Button size="small" danger onClick={() => confirmRelease(record.id, record.order_no)}>
            放单
          </Button>
        </Space>
      ),
    },
  ]

  return (
    <Card title="订单与跟单">
      <Card size="small" title="新建订单" style={{ marginBottom: 16 }}>
        <Form layout="vertical" onFinish={(values) => void createOrder(values)}>
          <Row gutter={16}>
            <Col xs={24} md={8}>
              <Form.Item label="订单号" name="order_no" rules={[{ required: true, message: "请填写订单号" }]}>
                <Input aria-label="订单号" />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item label="产品" name="product">
                <Input aria-label="订单产品" />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item label="金额" name="amount">
                <Input aria-label="订单金额" placeholder="例如 12500" />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={16}>
            <Col xs={24} md={8}>
              <Form.Item label="客户 ID（可留空）" name="customer_id">
                <Input aria-label="订单客户编号" />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item label="交期" name="delivery_date">
                <Input aria-label="订单交期" placeholder="例如 2026-12-30" />
              </Form.Item>
            </Col>
          </Row>
          <Button type="primary" htmlType="submit">
            创建订单
          </Button>
        </Form>
      </Card>

      <Table
        rowKey="id"
        size="small"
        dataSource={rows}
        locale={{ emptyText: "还没有订单" }}
        columns={columns}
      />

      <Drawer
        title={detail ? `订单详情 · ${detail.order_no}` : "订单详情"}
        width={560}
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
      >
        {detail ? (
          <Space direction="vertical" size={16} style={{ width: "100%" }}>
            <div>
              <div>产品：{detail.product || "未填写"}</div>
              <div>
                金额：{detail.amount || "未填写"} {detail.currency || ""}
              </div>
              <div>交期：{detail.delivery_date || "未填写"}</div>
              <div>付款状态：{detail.payment_status || "未收款"}</div>
            </div>

            {release && !release.released ? (
              <Alert
                type="error"
                showIcon
                icon={<WarningOutlined />}
                message="放单已被拦截"
                description={
                  <div>
                    <div>{release.message}</div>
                    {(release.blockers ?? []).length ? (
                      <ul style={{ margin: "8px 0 0", paddingLeft: 18 }}>
                        {(release.blockers ?? []).map((item) => (
                          <li key={item}>{item}</li>
                        ))}
                      </ul>
                    ) : null}
                  </div>
                }
              />
            ) : null}
            {release && release.released ? (
              <Alert type="success" showIcon message={release.message || "已放单"} />
            ) : null}

            <Space wrap>
              <Button
                type="primary"
                danger
                onClick={() => confirmRelease(detail.id, detail.order_no)}
              >
                放单
              </Button>
              <Button onClick={() => void markPaid(detail.id)}>标记付款状态为已收款</Button>
            </Space>

            <div>
              <div style={{ fontWeight: 600, marginBottom: 8 }}>里程碑时间线</div>
              <Timeline
                items={(detail.milestones ?? []).map((item) => ({
                  color: item.status === "done" ? "green" : "gray",
                  children: (
                    <div>
                      <Space>
                        <span style={{ fontWeight: 600 }}>{item.label}</span>
                        <Tag color={item.status === "done" ? "green" : "gold"}>
                          {item.status === "done" ? "已完成" : "未完成"}
                        </Tag>
                      </Space>
                      {item.completed_at ? (
                        <div style={{ color: "#86909c", fontSize: 12 }}>
                          完成时间：{formatTime(item.completed_at)}
                        </div>
                      ) : null}
                      {item.note ? <div>备注：{item.note}</div> : null}
                      {item.status !== "done" ? (
                        <Button
                          size="small"
                          style={{ marginTop: 6 }}
                          onClick={() => void completeMilestone(detail.id, item.key)}
                        >
                          标记完成
                        </Button>
                      ) : null}
                    </div>
                  ),
                }))}
              />
            </div>
          </Space>
        ) : null}
      </Drawer>
    </Card>
  )
}

function ComplaintTab() {
  const { message, modal } = App.useApp()
  const [rows, setRows] = useState<ComplaintRow[]>([])
  const [plan, setPlan] = useState<{ id: string; result: ComplaintPlan } | null>(null)

  async function load(): Promise<void> {
    try {
      const result = await api<{ complaints: ComplaintRow[] }>("/api/trade/complaints")
      setRows(result.complaints)
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "客诉列表读取失败")
    }
  }

  useEffect(() => {
    void load()
  }, [])

  async function createComplaint(values: {
    title: string
    category?: string
    impact?: string
    order_id?: string
  }): Promise<void> {
    try {
      await api<{ id: string; title: string }>("/api/trade/complaints", {
        method: "POST",
        body: JSON.stringify({
          title: values.title,
          category: values.category || "品质",
          impact: values.impact ?? "",
          order_id: values.order_id ?? "",
        }),
      })
      message.success("客诉已登记")
      await load()
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "客诉登记失败")
    }
  }

  async function loadPlan(id: string): Promise<void> {
    try {
      const result = await api<ComplaintPlan>(`/api/trade/complaints/${id}/resolution`, {
        method: "POST",
      })
      setPlan({ id, result })
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "客诉处理方案生成失败")
    }
  }

  async function closeComplaint(id: string, text: string): Promise<void> {
    try {
      await api<{ closed: boolean }>(`/api/trade/complaints/${id}/close`, {
        method: "POST",
        body: JSON.stringify({ resolution: text, reply_draft: "" }),
      })
      message.success("客诉已关闭并留痕")
      await load()
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "客诉关闭失败")
    }
  }

  function askClose(record: ComplaintRow): void {
    let text = ""
    modal.confirm({
      title: "确认关闭客诉",
      content: (
        <div>
          <div style={{ marginBottom: 8 }}>
            客诉「{record.title}」即将关闭，关闭后会写入处理方案并留痕归档，无法撤销。
          </div>
          <Input.TextArea
            aria-label="客诉处理方案"
            rows={4}
            placeholder="请填写处理方案，例如：补发 20 台并承担运费"
            onChange={(event) => {
              text = event.target.value
            }}
          />
        </div>
      ),
      okText: "确认关闭",
      cancelText: "取消",
      onOk: () => {
        if (!text.trim()) {
          message.warning("请填写处理方案后再关闭")
          return Promise.reject(new Error("缺少处理方案"))
        }
        return closeComplaint(record.id, text.trim())
      },
    })
  }

  const columns: TableColumnsType<ComplaintRow> = [
    { title: "标题", dataIndex: "title" },
    { title: "分类", dataIndex: "category", render: (value: string) => <Tag color="orange">{value || "其他"}</Tag> },
    { title: "影响", dataIndex: "impact", render: (value: string) => value || "未填写" },
    {
      title: "状态",
      dataIndex: "status",
      render: (value: string) => (
        <Tag color={value === "已关闭" ? "green" : "blue"}>{value || "已登记"}</Tag>
      ),
    },
    { title: "创建时间", dataIndex: "created_at", render: (value: string) => formatTime(value) },
    {
      title: "操作",
      key: "actions",
      render: (_value: unknown, record: ComplaintRow) => (
        <Space size={4} wrap>
          <Button size="small" onClick={() => void loadPlan(record.id)}>
            方案
          </Button>
          <Button size="small" disabled={record.status === "已关闭"} onClick={() => askClose(record)}>
            关闭
          </Button>
        </Space>
      ),
    },
  ]

  return (
    <Card title="客诉闭环">
      <Card size="small" title="登记客诉" style={{ marginBottom: 16 }}>
        <Form layout="vertical" onFinish={(values) => void createComplaint(values)}>
          <Row gutter={16}>
            <Col xs={24} md={8}>
              <Form.Item label="标题" name="title" rules={[{ required: true, message: "请填写客诉标题" }]}>
                <Input aria-label="客诉标题" />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item label="分类" name="category" initialValue="品质">
                <Select aria-label="客诉分类" options={COMPLAINT_CATEGORIES.map((item) => ({ value: item, label: item }))} />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item label="订单 ID" name="order_id">
                <Input aria-label="客诉订单编号" />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item label="影响说明" name="impact">
            <Input.TextArea aria-label="客诉影响说明" rows={3} placeholder="例如：300 台中有 20 台外观划伤，客户要求换货" />
          </Form.Item>
          <Button type="primary" htmlType="submit">
            登记客诉
          </Button>
        </Form>
      </Card>

      <Table
        rowKey="id"
        size="small"
        dataSource={rows}
        locale={{ emptyText: "还没有客诉记录" }}
        columns={columns}
      />

      {plan ? (
        <Card size="small" title="客诉处理方案草稿" style={{ marginTop: 16 }}>
          <Space direction="vertical" size={12} style={{ width: "100%" }}>
            <div>{plan.result.summary}</div>
            <div>
              <div style={{ fontWeight: 600, marginBottom: 4 }}>处理步骤</div>
              <ol style={{ margin: 0, paddingLeft: 20 }}>
                {(plan.result.steps ?? []).map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ol>
            </div>
            <div>
              <div style={{ fontWeight: 600, marginBottom: 4 }}>候选方案</div>
              <Space direction="vertical" size={4} style={{ width: "100%" }}>
                {(plan.result.candidates ?? []).map((item) => (
                  <div key={item.resolution}>
                    <Tag color="blue">{item.resolution}</Tag>
                    {item.description}
                  </div>
                ))}
              </Space>
            </div>
            <Alert type="warning" showIcon message={plan.result.note} />
          </Space>
        </Card>
      ) : null}
    </Card>
  )
}

/** 询盘是否超过 24 小时未响应。 */
function isOverdue(row: InquiryRow): boolean {
  if (row.responded_at) {
    return false
  }
  const seen = new Date(row.first_seen_at).getTime()
  if (Number.isNaN(seen)) {
    return false
  }
  return Date.now() - seen > 24 * 60 * 60 * 1000
}

/** 时间格式化（中文本地化）。 */
function formatTime(value: string): string {
  if (!value) {
    return "未记录"
  }
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return value
  }
  return date.toLocaleString("zh-CN", { hour12: false })
}

/** 放单请求：拦截原因需要完整读取响应体，故单独处理。 */
async function requestRelease(orderId: string): Promise<ReleaseOutcome> {
  const token = getToken()
  const response = await fetch(`/api/trade/orders/${encodeURIComponent(orderId)}/release`, {
    method: "POST",
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  })
  if (response.status === 401) {
    notifyUnauthorized()
    throw new ApiError("未登录或登录已过期", 401, "unauthorized")
  }
  const body = (await response.json().catch(() => ({}))) as {
    released?: boolean
    message?: string
    code?: string
    details?: { blockers?: string[] }
  }
  if (response.status === 422) {
    return {
      released: false,
      message: body.message || "放单被拦截",
      blockers: body.details?.blockers ?? [],
    }
  }
  if (!response.ok) {
    throw new ApiError(body.message || "放单失败", response.status, body.code || "error")
  }
  return { released: Boolean(body.released), message: body.message || "已放单", blockers: [] }
}
