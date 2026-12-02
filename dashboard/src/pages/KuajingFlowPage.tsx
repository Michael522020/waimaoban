/** 跨境电商全流程工作台：开店合规、选品测款、Listing、客服评价、库存补货、财务复盘。 */

import {
  Alert,
  App,
  Button,
  Card,
  Col,
  Collapse,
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
  Typography,
} from "antd"
import { DeleteOutlined, PlusOutlined } from "@ant-design/icons"
import { useState } from "react"

import { ApiError, api } from "../api"

// ---------- 开店合规 ----------

interface ComplianceItem {
  market?: string
  requirement?: string
}

interface ComplianceSection {
  key: string
  label: string
  items: (string | ComplianceItem)[]
  note: string
}

interface ComplianceReport {
  platform: string
  region: string
  category: string
  sections: ComplianceSection[]
  missing: string[]
  note: string
}

interface ComplianceForm {
  platform: string
  site?: string
  region?: string
  category?: string
}

// ---------- 选品与测款 ----------

interface SelectionForm {
  keyword: string
  search_trend?: number
  head_concentration?: number
  gross_margin?: number
  certification_barrier?: number
}

interface SelectionScore {
  keyword: string
  scores: Record<string, number>
  reasons: string[]
  missing: string[]
  note: string
}

interface MixSuggestion {
  mature: string[]
  trending: string[]
  innovative: string[]
  note: string
}

interface TestPlanForm {
  keyword: string
  unit_cost?: string
  retail_price?: string
  budget?: string
  daily_sales_estimate?: number
}

interface TestPlan {
  keyword: string
  metrics: string[]
  stop_loss: string
  scale_up: string
  notes: string[]
  missing: string[]
  note: string
}

// ---------- 商品与 Listing ----------

interface ListingForm {
  sku: string
  title?: string
  bullets?: string[]
  description?: string
  core_keywords?: string[]
}

interface ListingCheckResult {
  passed: boolean
  score: number
  violations: string[]
  keyword_warnings: string[]
  title_template: string
  note: string
}

interface ListingSubmitResult {
  submitted: boolean
  note: string
}

// ---------- 客服与评价 ----------

interface BuyerMessageForm {
  platform?: string
  subject?: string
  body?: string
  language?: string
}

interface BuyerMessageCreated {
  created: boolean
  platform: string
  subject: string
}

interface ReplyDraft {
  platform: string
  language: string
  questions: string[]
  answer_draft: string
  next_step: string
  note: string
}

interface ReplySendResult {
  sent: boolean
  reply: string
}

interface ReviewRow {
  rating?: number
  content?: string
  category?: string
}

interface ReviewInsight {
  sample_count: number
  counts: Record<string, number>
  top_painpoints: string[]
  improvements: string[]
  note: string
}

interface SolicitPlan {
  platform: string
  suggest_timing: string
  guidance: string[]
  note: string
}

// ---------- 库存与补货 ----------

interface StockRow {
  sku?: string
  stock?: number
  in_transit?: number
  daily_sales?: number
  age_days?: number
  lead_time_days?: number
}

interface StockAlert {
  sku: string
  kind: string
  message: string
  value: number
}

interface StockAlerts {
  alerts: StockAlert[]
  stockout: StockAlert[]
  overstock: StockAlert[]
}

interface RestockForm {
  sku: string
  stock?: number
  in_transit?: number
  daily_sales?: number
  lead_time_days?: number
}

interface RestockPlan {
  sku: string
  suggestion: number
  days_left: number
  suggest_at?: string
  reason: string
  missing: string[]
}

// ---------- 财务与复盘 ----------

interface ProfitForm {
  sku: string
  revenue?: number
  purchase?: number
  freight?: number
  commission?: number
  ad?: number
  return_loss?: number
  currency?: string
  rate_note?: string
}

interface ProfitResult {
  sku: string
  revenue: number
  costs: Record<string, number>
  missing_costs: string[]
  profit: number | null
  margin: number | null
  currency: string
  rate_note: string
  complete: boolean
  note: string
}

interface SettlementForm {
  gross?: number
  refund?: number
  commission?: number
  storage_fee?: number
  ad_cost?: number
  logistics?: number
  expected_net?: number
}

interface SettlementResult {
  net: number
  items: Record<string, number>
  matched: boolean | null
  difference?: number
  note: string
}

interface WeeklyForm {
  traffic?: number
  conversion?: number
  profit_margin?: number
  stockout_skus?: number
  overstock_skus?: number
}

interface WeeklyReview {
  metrics: Record<string, number>
  findings: string[]
  actions: string[]
}

const REVIEW_CATEGORIES = ["品质", "物流", "描述不符", "使用问题", "其他"]

export function KuajingFlowPage() {
  const { message, modal } = App.useApp()
  const [selectionForm] = Form.useForm<SelectionForm>()
  const [buyerForm] = Form.useForm<BuyerMessageForm>()

  const [compliance, setCompliance] = useState<ComplianceReport | null>(null)
  const [selection, setSelection] = useState<SelectionScore | null>(null)
  const [mix, setMix] = useState<MixSuggestion | null>(null)
  const [testPlan, setTestPlan] = useState<TestPlan | null>(null)
  const [listing, setListing] = useState<ListingCheckResult | null>(null)
  const [listingSubmit, setListingSubmit] = useState<ListingSubmitResult | null>(null)
  const [listingError, setListingError] = useState<string>("")
  const [buyerMessage, setBuyerMessage] = useState<BuyerMessageCreated | null>(null)
  const [replyDraft, setReplyDraft] = useState<ReplyDraft | null>(null)
  const [replySent, setReplySent] = useState<ReplySendResult | null>(null)
  const [replyError, setReplyError] = useState<string>("")
  const [reviewInsight, setReviewInsight] = useState<ReviewInsight | null>(null)
  const [solicit, setSolicit] = useState<SolicitPlan | null>(null)
  const [stockAlerts, setStockAlerts] = useState<StockAlerts | null>(null)
  const [restock, setRestock] = useState<RestockPlan | null>(null)
  const [profit, setProfit] = useState<ProfitResult | null>(null)
  const [settlement, setSettlement] = useState<SettlementResult | null>(null)
  const [weekly, setWeekly] = useState<WeeklyReview | null>(null)

  async function loadCompliance(values: ComplianceForm): Promise<void> {
    try {
      setCompliance(
        await api<ComplianceReport>("/api/kuajing/flow/compliance", {
          method: "POST",
          body: JSON.stringify({
            platform: values.platform,
            site: values.site ?? "",
            region: values.region ?? "",
            category: values.category ?? "",
          }),
        }),
      )
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "合规体检报告生成失败")
    }
  }

  function selectionPayload(values: SelectionForm): Record<string, unknown> {
    return {
      keyword: values.keyword,
      category: "",
      search_trend: values.search_trend ?? null,
      head_concentration: values.head_concentration ?? null,
      gross_margin: values.gross_margin ?? null,
      certification_barrier: values.certification_barrier ?? null,
    }
  }

  async function scoreSelection(values: SelectionForm): Promise<void> {
    try {
      setSelection(
        await api<SelectionScore>("/api/kuajing/flow/selection", {
          method: "POST",
          body: JSON.stringify(selectionPayload(values)),
        }),
      )
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "选品四维评估失败")
    }
  }

  async function requestMix(): Promise<void> {
    let values: SelectionForm
    try {
      values = await selectionForm.validateFields()
    } catch {
      return
    }
    try {
      setMix(
        await api<MixSuggestion>("/api/kuajing/flow/mix", {
          method: "POST",
          body: JSON.stringify(selectionPayload(values)),
        }),
      )
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "721 组合建议生成失败")
    }
  }

  async function loadTestPlan(values: TestPlanForm): Promise<void> {
    try {
      setTestPlan(
        await api<TestPlan>("/api/kuajing/flow/test-plan", {
          method: "POST",
          body: JSON.stringify({
            keyword: values.keyword,
            unit_cost: values.unit_cost ?? "",
            retail_price: values.retail_price ?? "",
            budget: values.budget ?? "",
            daily_sales_estimate: values.daily_sales_estimate ?? null,
          }),
        }),
      )
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "测款方案生成失败")
    }
  }

  async function checkListing(values: ListingForm): Promise<void> {
    try {
      setListing(
        await api<ListingCheckResult>("/api/kuajing/flow/listing/check", {
          method: "POST",
          body: JSON.stringify({
            sku: values.sku,
            title: values.title ?? "",
            bullets: values.bullets ?? [],
            description: values.description ?? "",
            core_keywords: values.core_keywords ?? [],
          }),
        }),
      )
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "Listing 检查失败")
    }
  }

  async function submitListing(confirmed: boolean): Promise<void> {
    try {
      const result = await api<ListingSubmitResult>("/api/kuajing/flow/listing/submit", {
        method: "POST",
        body: JSON.stringify({ confirmed }),
      })
      setListingSubmit(result)
      setListingError("")
      message.success("已记录提交意图")
    } catch (error) {
      const reason = error instanceof ApiError ? error.message : "上架提交失败"
      setListingError(reason)
      message.error(reason)
    }
  }

  function confirmSubmitListing(): void {
    modal.confirm({
      title: "确认提交上架",
      content: "确认前请确保违规项已修改。若选择暂不提交，将以未确认状态提交，由后端返回拒绝原因。",
      okText: "确认提交",
      cancelText: "暂不提交",
      onOk: () => void submitListing(true),
      onCancel: () => void submitListing(false),
    })
  }

  async function registerBuyerMessage(values: BuyerMessageForm): Promise<void> {
    try {
      setBuyerMessage(
        await api<BuyerMessageCreated>("/api/kuajing/flow/buyer-messages", {
          method: "POST",
          body: JSON.stringify({
            platform: values.platform ?? "",
            subject: values.subject ?? "",
            body: values.body ?? "",
            language: values.language ?? "",
          }),
        }),
      )
      message.success("买家消息已登记")
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "买家消息登记失败")
    }
  }

  async function draftReply(): Promise<void> {
    let values: BuyerMessageForm
    try {
      values = await buyerForm.validateFields()
    } catch {
      return
    }
    try {
      setReplyDraft(
        await api<ReplyDraft>("/api/kuajing/flow/buyer-messages/reply-draft", {
          method: "POST",
          body: JSON.stringify({
            platform: values.platform ?? "",
            subject: values.subject ?? "",
            body: values.body ?? "",
            language: values.language ?? "",
          }),
        }),
      )
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "回复草稿生成失败")
    }
  }

  async function sendReply(confirmed: boolean): Promise<void> {
    if (!replyDraft) {
      message.warning("请先生成回复草稿")
      return
    }
    try {
      const result = await api<ReplySendResult>("/api/kuajing/flow/buyer-messages/send", {
        method: "POST",
        body: JSON.stringify({ reply: replyDraft.answer_draft, confirmed }),
      })
      setReplySent(result)
      setReplyError("")
      message.success("买家回复已发送")
    } catch (error) {
      const reason = error instanceof ApiError ? error.message : "买家回复发送失败"
      setReplyError(reason)
      message.error(reason)
    }
  }

  function confirmSendReply(): void {
    modal.confirm({
      title: "确认发送买家回复",
      content: "回复发出后买家即可看到。若选择暂不发送，将以未确认状态提交，由后端返回拒绝原因。",
      okText: "确认发送",
      cancelText: "暂不发送",
      onOk: () => void sendReply(true),
      onCancel: () => void sendReply(false),
    })
  }

  async function analyzeReviews(values: { reviews?: ReviewRow[] }): Promise<void> {
    const rows = (values.reviews ?? []).map((row) => ({
      rating: row.rating ?? 5,
      content: row.content ?? "",
      category: row.category ?? "",
    }))
    try {
      setReviewInsight(
        await api<ReviewInsight>("/api/kuajing/flow/reviews/analyze", {
          method: "POST",
          body: JSON.stringify(rows),
        }),
      )
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "评价分析失败")
    }
  }

  async function loadSolicitPlan(values: { platform?: string }): Promise<void> {
    try {
      setSolicit(
        await api<SolicitPlan>("/api/kuajing/flow/solicit-plan", {
          method: "POST",
          body: JSON.stringify({ platform: values.platform ?? "", site: "", region: "", category: "" }),
        }),
      )
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "索评时机建议生成失败")
    }
  }

  async function checkStock(values: { skus?: StockRow[] }): Promise<void> {
    const rows = (values.skus ?? []).map((row) => ({
      sku: row.sku ?? "",
      stock: row.stock ?? 0,
      in_transit: row.in_transit ?? 0,
      daily_sales: row.daily_sales ?? 0,
      age_days: row.age_days ?? 0,
      lead_time_days: row.lead_time_days ?? 30,
    }))
    try {
      setStockAlerts(
        await api<StockAlerts>("/api/kuajing/flow/stock/check", {
          method: "POST",
          body: JSON.stringify(rows),
        }),
      )
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "库存预警检查失败")
    }
  }

  async function loadRestock(values: RestockForm): Promise<void> {
    try {
      setRestock(
        await api<RestockPlan>("/api/kuajing/flow/restock", {
          method: "POST",
          body: JSON.stringify({
            sku: values.sku,
            stock: values.stock ?? 0,
            in_transit: values.in_transit ?? 0,
            daily_sales: values.daily_sales ?? 0,
            age_days: 0,
            lead_time_days: values.lead_time_days ?? 30,
          }),
        }),
      )
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "补货建议生成失败")
    }
  }

  async function calcProfit(values: ProfitForm): Promise<void> {
    try {
      setProfit(
        await api<ProfitResult>("/api/kuajing/flow/profit", {
          method: "POST",
          body: JSON.stringify({
            sku: values.sku,
            revenue: values.revenue ?? 0,
            purchase: values.purchase ?? null,
            freight: values.freight ?? null,
            commission: values.commission ?? null,
            ad: values.ad ?? null,
            return_loss: values.return_loss ?? null,
            currency: values.currency ?? "USD",
            rate_note: values.rate_note ?? "",
          }),
        }),
      )
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "利润核算失败")
    }
  }

  async function checkSettlement(values: SettlementForm): Promise<void> {
    try {
      setSettlement(
        await api<SettlementResult>("/api/kuajing/flow/settlement", {
          method: "POST",
          body: JSON.stringify({
            period: "",
            gross: values.gross ?? 0,
            refund: values.refund ?? 0,
            commission: values.commission ?? 0,
            storage_fee: values.storage_fee ?? 0,
            ad_cost: values.ad_cost ?? 0,
            logistics: values.logistics ?? 0,
            expected_net: values.expected_net ?? null,
            currency: "USD",
            rate_note: "",
          }),
        }),
      )
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "结算对账失败")
    }
  }

  async function loadWeeklyReview(values: WeeklyForm): Promise<void> {
    try {
      setWeekly(
        await api<WeeklyReview>("/api/kuajing/flow/review/weekly", {
          method: "POST",
          body: JSON.stringify({
            traffic: values.traffic ?? 0,
            conversion: values.conversion ?? 0,
            profit_margin: values.profit_margin ?? 0,
            stockout_skus: values.stockout_skus ?? 0,
            overstock_skus: values.overstock_skus ?? 0,
          }),
        }),
      )
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "周复盘生成失败")
    }
  }

  return (
    <Tabs
      items={[
        {
          key: "compliance",
          label: "开店合规",
          children: (
            <Card title="开店合规体检">
              <Form layout="vertical" onFinish={(values: ComplianceForm) => void loadCompliance(values)}>
                <Form.Item name="platform" label="平台" rules={[{ required: true, message: "请填写平台" }]}>
                  <Input aria-label="平台" placeholder="例如 Amazon" />
                </Form.Item>
                <Form.Item name="site" label="站点">
                  <Input aria-label="站点" placeholder="例如 美国站" />
                </Form.Item>
                <Form.Item name="region" label="区域" rules={[{ required: true, message: "请填写区域" }]}>
                  <Input aria-label="区域" placeholder="例如 美国 / 欧盟 / 日本" />
                </Form.Item>
                <Form.Item name="category" label="品类">
                  <Input aria-label="品类" placeholder="例如 厨房小电" />
                </Form.Item>
                <Button type="primary" htmlType="submit">
                  生成合规体检报告
                </Button>
              </Form>

              {compliance ? (
                <div style={{ marginTop: 16 }}>
                  <Space wrap>
                    <Tag color="blue">平台：{compliance.platform}</Tag>
                    <Tag color="blue">区域：{compliance.region}</Tag>
                    {compliance.category ? <Tag color="blue">品类：{compliance.category}</Tag> : null}
                  </Space>
                  {compliance.missing?.length ? (
                    <Alert
                      style={{ marginTop: 12 }}
                      type="warning"
                      showIcon
                      message="缺失维度"
                      description={
                        <Space wrap>
                          {(compliance.missing ?? []).map((item) => (
                            <Tag key={item} color="red">
                              {item}
                            </Tag>
                          ))}
                        </Space>
                      }
                    />
                  ) : null}
                  <Collapse
                    style={{ marginTop: 12 }}
                    items={(compliance.sections ?? []).map((section) => ({
                      key: section.key,
                      label: section.label,
                      children: (
                        <Space direction="vertical" size={8} style={{ width: "100%" }}>
                          {section.items.length === 0 ? (
                            <Typography.Text type="secondary">该分区没有条目</Typography.Text>
                          ) : null}
                          {section.items.map((item, index) => {
                            if (typeof item === "string") {
                              return (
                                <Typography.Paragraph key={`${section.key}-${index}`} style={{ marginBottom: 0 }}>
                                  {item}
                                </Typography.Paragraph>
                              )
                            }
                            return (
                              <Typography.Paragraph
                                key={`${section.key}-${index}`}
                                style={{ marginBottom: 0 }}
                              >
                                <Tag color="geekblue">{item.market}</Tag>
                                {item.requirement}
                              </Typography.Paragraph>
                            )
                          })}
                          <Alert type="info" showIcon message={section.note} />
                        </Space>
                      ),
                    }))}
                  />
                  <Alert style={{ marginTop: 12 }} type="info" showIcon message={compliance.note} />
                </div>
              ) : null}
            </Card>
          ),
        },
        {
          key: "selection",
          label: "选品与测款",
          children: (
            <Space direction="vertical" size={16} style={{ width: "100%" }}>
              <Card title="选品四维评估">
                <Form
                  form={selectionForm}
                  layout="vertical"
                  onFinish={(values: SelectionForm) => void scoreSelection(values)}
                >
                  <Form.Item name="keyword" label="关键词" rules={[{ required: true, message: "请填写关键词" }]}>
                    <Input aria-label="选品关键词" placeholder="例如 portable blender" />
                  </Form.Item>
                  <Row gutter={16}>
                    <Col span={12}>
                      <Form.Item name="search_trend" label="搜索趋势">
                        <InputNumber aria-label="搜索趋势" style={{ width: "100%" }} placeholder="留空视为该维度缺失" />
                      </Form.Item>
                    </Col>
                    <Col span={12}>
                      <Form.Item name="head_concentration" label="头部集中度">
                        <InputNumber
                          aria-label="头部集中度"
                          style={{ width: "100%" }}
                          placeholder="留空视为该维度缺失"
                        />
                      </Form.Item>
                    </Col>
                    <Col span={12}>
                      <Form.Item name="gross_margin" label="毛利率">
                        <InputNumber aria-label="毛利率" style={{ width: "100%" }} placeholder="留空视为该维度缺失" />
                      </Form.Item>
                    </Col>
                    <Col span={12}>
                      <Form.Item name="certification_barrier" label="认证门槛">
                        <InputNumber
                          aria-label="认证门槛"
                          style={{ width: "100%" }}
                          placeholder="留空视为该维度缺失"
                        />
                      </Form.Item>
                    </Col>
                  </Row>
                  <Space>
                    <Button type="primary" htmlType="submit">
                      四维评估
                    </Button>
                    <Button onClick={() => void requestMix()}>721 组合建议</Button>
                  </Space>
                </Form>

                {selection ? (
                  <div style={{ marginTop: 16 }}>
                    <Row gutter={16}>
                      <Col span={8}>
                        <Statistic title="总分" value={selection.scores["总分"]} precision={1} />
                      </Col>
                      <Col span={16}>
                        <Space wrap>
                          {["市场", "竞争", "利润", "风险"].map((name) => (
                            <Tag key={name} color="blue">
                              {name} {selection.scores[name]}
                            </Tag>
                          ))}
                        </Space>
                        <div style={{ marginTop: 8 }}>
                          <Typography.Text type="secondary">打分依据：</Typography.Text>
                          <Typography.Text>{selection.reasons.join("；") || "无"}</Typography.Text>
                        </div>
                      </Col>
                    </Row>
                    {selection.missing?.length ? (
                      <Alert
                        style={{ marginTop: 12 }}
                        type="warning"
                        showIcon
                        message="缺失维度"
                        description={
                          <Space wrap>
                            {(selection.missing ?? []).map((item) => (
                              <Tag key={item} color="red">
                                {item}
                              </Tag>
                            ))}
                          </Space>
                        }
                      />
                    ) : null}
                    <Alert style={{ marginTop: 12 }} type="info" showIcon message={selection.note} />
                  </div>
                ) : null}
              </Card>

              {mix ? (
                <Card title="721 组合建议">
                  <Row gutter={16}>
                    <Col span={8}>
                      <Card size="small" title="成熟品">
                        {mix.mature.length ? mix.mature.join("、") : "暂无"}
                      </Card>
                    </Col>
                    <Col span={8}>
                      <Card size="small" title="趋势品">
                        {mix.trending.length ? mix.trending.join("、") : "暂无"}
                      </Card>
                    </Col>
                    <Col span={8}>
                      <Card size="small" title="创新品">
                        {mix.innovative.length ? mix.innovative.join("、") : "暂无"}
                      </Card>
                    </Col>
                  </Row>
                  <Alert style={{ marginTop: 12 }} type="info" showIcon message={mix.note} />
                </Card>
              ) : null}

              <Card title="测款方案">
                <Form layout="vertical" onFinish={(values: TestPlanForm) => void loadTestPlan(values)}>
                  <Form.Item name="keyword" label="测款品类" rules={[{ required: true, message: "请填写测款品类" }]}>
                    <Input aria-label="测款品类" placeholder="例如 便携式搅拌机" />
                  </Form.Item>
                  <Row gutter={16}>
                    <Col span={12}>
                      <Form.Item name="unit_cost" label="采购成本">
                        <Input aria-label="采购成本" placeholder="例如 18.5" />
                      </Form.Item>
                    </Col>
                    <Col span={12}>
                      <Form.Item name="retail_price" label="零售价">
                        <Input aria-label="零售价" placeholder="例如 39.9" />
                      </Form.Item>
                    </Col>
                    <Col span={12}>
                      <Form.Item name="budget" label="测款预算">
                        <Input aria-label="测款预算" placeholder="例如 2000" />
                      </Form.Item>
                    </Col>
                    <Col span={12}>
                      <Form.Item name="daily_sales_estimate" label="日均销量预估">
                        <InputNumber
                          aria-label="日均销量预估"
                          style={{ width: "100%" }}
                          placeholder="留空视为该数据缺失"
                        />
                      </Form.Item>
                    </Col>
                  </Row>
                  <Button type="primary" htmlType="submit">
                    生成测款方案
                  </Button>
                </Form>

                {testPlan ? (
                  <div style={{ marginTop: 16 }}>
                    <Typography.Paragraph>观察指标：</Typography.Paragraph>
                    <ul>
                      {(testPlan.metrics ?? []).map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                    <Alert
                      style={{ marginTop: 8 }}
                      type="error"
                      showIcon
                      message={`止损线：${testPlan.stop_loss}`}
                    />
                    <Alert
                      style={{ marginTop: 8 }}
                      type="success"
                      showIcon
                      message={`放量线：${testPlan.scale_up}`}
                    />
                    <div style={{ marginTop: 12 }}>
                      <Typography.Paragraph>测算说明：</Typography.Paragraph>
                      <ul>
                        {testPlan.notes.map((item) => (
                          <li key={item}>{item}</li>
                        ))}
                      </ul>
                    </div>
                    {testPlan.missing?.length ? (
                      <Space wrap>
                        <Typography.Text type="secondary">缺失项：</Typography.Text>
                        {(testPlan.missing ?? []).map((item) => (
                          <Tag key={item} color="red">
                            {item}
                          </Tag>
                        ))}
                      </Space>
                    ) : null}
                    <Alert style={{ marginTop: 12 }} type="info" showIcon message={testPlan.note} />
                  </div>
                ) : null}
              </Card>
            </Space>
          ),
        },
        {
          key: "listing",
          label: "商品与 Listing",
          children: (
            <Card title="Listing 合规与埋词检查">
              <Form layout="vertical" onFinish={(values: ListingForm) => void checkListing(values)}>
                <Form.Item name="sku" label="SKU" rules={[{ required: true, message: "请填写 SKU" }]}>
                  <Input aria-label="Listing SKU" placeholder="例如 JM-001" />
                </Form.Item>
                <Form.Item name="title" label="标题">
                  <Input aria-label="Listing 标题" placeholder="品牌 + 核心关键词 + 关键属性 + 特性 + 场景" />
                </Form.Item>
                <Form.List name="bullets">
                  {(fields, { add, remove }) => (
                    <Space direction="vertical" style={{ width: "100%" }}>
                      <Typography.Text type="secondary">五点描述</Typography.Text>
                      {fields.map((field) => (
                        <Space key={field.key} align="start">
                          <Form.Item {...field} name={field.name} noStyle>
                            <Input
                              aria-label={`五点描述第 ${field.name + 1} 条`}
                              style={{ width: 420 }}
                              placeholder={`第 ${field.name + 1} 点`}
                            />
                          </Form.Item>
                          <Button
                            type="text"
                            aria-label="删除要点"
                            icon={<DeleteOutlined />}
                            onClick={() => remove(field.name)}
                          />
                        </Space>
                      ))}
                      <Button type="dashed" icon={<PlusOutlined />} onClick={() => add("")}>
                        添加要点
                      </Button>
                    </Space>
                  )}
                </Form.List>
                <Form.Item name="description" label="详情描述">
                  <Input.TextArea aria-label="详情描述" rows={4} placeholder="可选" />
                </Form.Item>
                <Form.Item name="core_keywords" label="核心关键词">
                  <Select
                    aria-label="核心关键词"
                    mode="tags"
                    placeholder="输入后回车添加，可多个"
                    style={{ width: "100%" }}
                  />
                </Form.Item>
                <Space>
                  <Button type="primary" htmlType="submit">
                    检查
                  </Button>
                  <Button onClick={confirmSubmitListing}>提交上架</Button>
                </Space>
              </Form>

              {listing ? (
                <div style={{ marginTop: 16 }}>
                  <Row gutter={16} align="middle">
                    <Col span={12}>
                      <Space wrap>
                        <Tag color={listing.passed ? "green" : "red"}>
                          {listing.passed ? "检查通过" : "未通过"}
                        </Tag>
                        <Statistic title="评分" value={listing.score} />
                      </Space>
                    </Col>
                  </Row>

                  {listing.violations?.length ? (
                    <div style={{ marginTop: 12 }}>
                      <Typography.Text strong>违规项</Typography.Text>
                      {(listing.violations ?? []).map((item) => (
                        <Alert key={item} style={{ marginTop: 8 }} type="error" showIcon message={item} />
                      ))}
                    </div>
                  ) : null}

                  {(listing.keyword_warnings ?? []).length ? (
                    <div style={{ marginTop: 12 }}>
                      <Typography.Text strong>埋词提醒</Typography.Text>
                      {(listing.keyword_warnings ?? []).map((item) => (
                        <Alert key={item} style={{ marginTop: 8 }} type="warning" showIcon message={item} />
                      ))}
                    </div>
                  ) : null}

                  <Alert
                    style={{ marginTop: 12 }}
                    type="info"
                    showIcon
                    message={`标题模板参考：${listing.title_template}`}
                  />

                  <Alert style={{ marginTop: 12 }} type="info" showIcon message={listing.note} />
                </div>
              ) : null}

              {listingSubmit ? (
                <Alert style={{ marginTop: 12 }} type="success" showIcon message={listingSubmit.note} />
              ) : null}

              {listingError ? (
                <Alert style={{ marginTop: 12 }} type="error" showIcon message={listingError} />
              ) : null}
            </Card>
          ),
        },
        {
          key: "service",
          label: "客服与评价",
          children: (
            <Space direction="vertical" size={16} style={{ width: "100%" }}>
              <Card title="买家消息与回复草稿">
                <Form form={buyerForm} layout="vertical" onFinish={(values: BuyerMessageForm) => void registerBuyerMessage(values)}>
                  <Row gutter={16}>
                    <Col span={12}>
                      <Form.Item name="platform" label="平台">
                        <Input aria-label="买家消息平台" placeholder="例如 Amazon" />
                      </Form.Item>
                    </Col>
                    <Col span={12}>
                      <Form.Item name="language" label="语言">
                        <Input aria-label="买家消息语言" placeholder="例如 en" />
                      </Form.Item>
                    </Col>
                  </Row>
                  <Form.Item name="subject" label="主题" rules={[{ required: true, message: "请填写主题" }]}>
                    <Input aria-label="买家消息主题" placeholder="买家咨询主题" />
                  </Form.Item>
                  <Form.Item name="body" label="正文">
                    <Input.TextArea aria-label="买家消息正文" rows={4} placeholder="买家原话" />
                  </Form.Item>
                  <Space>
                    <Button type="primary" htmlType="submit">
                      登记买家消息
                    </Button>
                    <Button onClick={() => void draftReply()}>生成回复草稿</Button>
                  </Space>
                </Form>

                {buyerMessage ? (
                  <Alert
                    style={{ marginTop: 12 }}
                    type="success"
                    showIcon
                    message={`已登记：${buyerMessage.platform} / ${buyerMessage.subject}`}
                  />
                ) : null}

                {replyDraft ? (
                  <div style={{ marginTop: 16 }}>
                    <Typography.Paragraph strong>应答框架</Typography.Paragraph>
                    <ul>
                      {replyDraft.questions.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                    <Typography.Paragraph strong>回复草稿</Typography.Paragraph>
                    <Typography.Paragraph>{replyDraft.answer_draft}</Typography.Paragraph>
                    <Typography.Paragraph>下一步：{replyDraft.next_step}</Typography.Paragraph>
                    <Alert type="info" showIcon message={replyDraft.note} />
                    <Button style={{ marginTop: 12 }} onClick={confirmSendReply}>
                      发送回复
                    </Button>
                    {replySent ? (
                      <Alert style={{ marginTop: 12 }} type="success" showIcon message="买家回复已发送" />
                    ) : null}
                    {replyError ? (
                      <Alert style={{ marginTop: 12 }} type="error" showIcon message={replyError} />
                    ) : null}
                  </div>
                ) : null}
              </Card>

              <Card title="评价分析与 VOC 洞察">
                <Form
                  layout="vertical"
                  onFinish={(values: { reviews?: ReviewRow[] }) => void analyzeReviews(values)}
                >
                  <Form.List
                    name="reviews"
                    initialValue={[{ rating: 5, content: "" }]}
                  >
                    {(fields, { add, remove }) => (
                      <Space direction="vertical" size={12} style={{ width: "100%" }}>
                        <Row gutter={12}>
                          <Col span={4}>评分</Col>
                          <Col span={12}>内容</Col>
                          <Col span={6}>分类</Col>
                          <Col span={2} />
                        </Row>
                        {fields.map((field) => (
                          <Row key={field.key} gutter={12} align="middle">
                            <Col span={4}>
                              <Form.Item {...field} name={[field.name, "rating"]} noStyle>
                                <InputNumber
                                  aria-label={`评价第 ${field.name + 1} 条评分`}
                                  min={1}
                                  max={5}
                                  style={{ width: "100%" }}
                                />
                              </Form.Item>
                            </Col>
                            <Col span={12}>
                              <Form.Item {...field} name={[field.name, "content"]} noStyle>
                                <Input
                                  aria-label={`评价第 ${field.name + 1} 条内容`}
                                  placeholder="买家原话"
                                />
                              </Form.Item>
                            </Col>
                            <Col span={6}>
                              <Form.Item {...field} name={[field.name, "category"]} noStyle>
                                <Select
                                  aria-label={`评价第 ${field.name + 1} 条分类`}
                                  placeholder="留空自动归类"
                                  options={REVIEW_CATEGORIES.map((item) => ({ value: item, label: item }))}
                                />
                              </Form.Item>
                            </Col>
                            <Col span={2}>
                              <Button
                                type="text"
                                aria-label="删除评价"
                                icon={<DeleteOutlined />}
                                onClick={() => remove(field.name)}
                              />
                            </Col>
                          </Row>
                        ))}
                        <div>
                          <Button type="dashed" icon={<PlusOutlined />} onClick={() => add({ rating: 5, content: "" })}>
                            添加评价
                          </Button>
                        </div>
                      </Space>
                    )}
                  </Form.List>
                  <Button type="primary" htmlType="submit" style={{ marginTop: 12 }}>
                    分析评价
                  </Button>
                </Form>

                {reviewInsight ? (
                  <div style={{ marginTop: 16 }}>
                    <Typography.Paragraph>样本量：{reviewInsight.sample_count}</Typography.Paragraph>
                    <Space wrap>
                      {Object.entries(reviewInsight.counts).map(([name, count]) => (
                        <Tag key={name} color={count > 0 ? "blue" : "default"}>
                          {name} {count}
                        </Tag>
                      ))}
                    </Space>
                    <Typography.Paragraph strong style={{ marginTop: 12 }}>
                      高频痛点
                    </Typography.Paragraph>
                    <ul>
                      {reviewInsight.top_painpoints.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                    <Typography.Paragraph strong>产品改进清单</Typography.Paragraph>
                    <ul>
                      {reviewInsight.improvements.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                    <Alert type="info" showIcon message={reviewInsight.note} />
                  </div>
                ) : null}
              </Card>

              <Card title="索评时机建议">
                <Form layout="vertical" onFinish={(values: { platform?: string }) => void loadSolicitPlan(values)}>
                  <Form.Item name="platform" label="平台" rules={[{ required: true, message: "请填写平台" }]}>
                    <Input aria-label="索评平台" placeholder="例如 Amazon" />
                  </Form.Item>
                  <Button type="primary" htmlType="submit">
                    生成索评时机建议
                  </Button>
                </Form>

                {solicit ? (
                  <div style={{ marginTop: 16 }}>
                    <Alert type="success" showIcon message={`建议时机：${solicit.suggest_timing}`} />
                    <div style={{ marginTop: 12 }}>
                      <Typography.Paragraph strong>操作指引</Typography.Paragraph>
                      <ul>
                        {solicit.guidance.map((item) => (
                          <li key={item}>{item}</li>
                        ))}
                      </ul>
                    </div>
                    <Alert type="info" showIcon message={solicit.note} />
                  </div>
                ) : null}
              </Card>
            </Space>
          ),
        },
        {
          key: "inventory",
          label: "库存与补货",
          children: (
            <Space direction="vertical" size={16} style={{ width: "100%" }}>
              <Card title="库存双预警">
                <Form layout="vertical" onFinish={(values: { skus?: StockRow[] }) => void checkStock(values)}>
                  <Form.List
                    name="skus"
                    initialValue={[{ sku: "", stock: 0, in_transit: 0, daily_sales: 0, age_days: 0, lead_time_days: 30 }]}
                  >
                    {(fields, { add, remove }) => (
                      <Space direction="vertical" size={12} style={{ width: "100%" }}>
                        <Row gutter={12}>
                          <Col span={5}>SKU</Col>
                          <Col span={3}>库存</Col>
                          <Col span={3}>在途</Col>
                          <Col span={3}>日均销量</Col>
                          <Col span={3}>库龄</Col>
                          <Col span={3}>备货周期</Col>
                          <Col span={2} />
                        </Row>
                        {fields.map((field) => (
                          <Row key={field.key} gutter={12} align="middle">
                            <Col span={5}>
                              <Form.Item {...field} name={[field.name, "sku"]} noStyle>
                                <Input aria-label={`库存第 ${field.name + 1} 条 SKU`} />
                              </Form.Item>
                            </Col>
                            <Col span={3}>
                              <Form.Item {...field} name={[field.name, "stock"]} noStyle>
                                <InputNumber aria-label={`库存第 ${field.name + 1} 条库存`} style={{ width: "100%" }} />
                              </Form.Item>
                            </Col>
                            <Col span={3}>
                              <Form.Item {...field} name={[field.name, "in_transit"]} noStyle>
                                <InputNumber aria-label={`库存第 ${field.name + 1} 条在途`} style={{ width: "100%" }} />
                              </Form.Item>
                            </Col>
                            <Col span={3}>
                              <Form.Item {...field} name={[field.name, "daily_sales"]} noStyle>
                                <InputNumber
                                  aria-label={`库存第 ${field.name + 1} 条日均销量`}
                                  style={{ width: "100%" }}
                                />
                              </Form.Item>
                            </Col>
                            <Col span={3}>
                              <Form.Item {...field} name={[field.name, "age_days"]} noStyle>
                                <InputNumber aria-label={`库存第 ${field.name + 1} 条库龄`} style={{ width: "100%" }} />
                              </Form.Item>
                            </Col>
                            <Col span={3}>
                              <Form.Item {...field} name={[field.name, "lead_time_days"]} noStyle>
                                <InputNumber
                                  aria-label={`库存第 ${field.name + 1} 条备货周期`}
                                  style={{ width: "100%" }}
                                />
                              </Form.Item>
                            </Col>
                            <Col span={2}>
                              <Button
                                type="text"
                                aria-label="删除库存行"
                                icon={<DeleteOutlined />}
                                onClick={() => remove(field.name)}
                              />
                            </Col>
                          </Row>
                        ))}
                        <div>
                          <Button
                            type="dashed"
                            icon={<PlusOutlined />}
                            onClick={() =>
                              add({ sku: "", stock: 0, in_transit: 0, daily_sales: 0, age_days: 0, lead_time_days: 30 })
                            }
                          >
                            添加 SKU
                          </Button>
                        </div>
                      </Space>
                    )}
                  </Form.List>
                  <Button type="primary" htmlType="submit" style={{ marginTop: 12 }}>
                    库存预警
                  </Button>
                </Form>

                {stockAlerts ? (
                  <Space direction="vertical" size={16} style={{ width: "100%", marginTop: 16 }}>
                    <div>
                      <Typography.Paragraph strong>断货预警</Typography.Paragraph>
                      {stockAlerts.stockout.length === 0 ? (
                        <Alert type="success" showIcon message="没有断货预警" />
                      ) : (
                        stockAlerts.stockout.map((item) => (
                          <Alert
                            key={`${item.sku}-${item.kind}`}
                            style={{ marginTop: 8 }}
                            type="warning"
                            showIcon
                            message={`${item.sku}：${item.message}`}
                          />
                        ))
                      )}
                    </div>
                    <div>
                      <Typography.Paragraph strong>积压预警</Typography.Paragraph>
                      {stockAlerts.overstock.length === 0 ? (
                        <Alert type="success" showIcon message="没有积压预警" />
                      ) : (
                        stockAlerts.overstock.map((item) => (
                          <Alert
                            key={`${item.sku}-${item.kind}`}
                            style={{ marginTop: 8 }}
                            type="warning"
                            showIcon
                            message={`${item.sku}：${item.message}`}
                          />
                        ))
                      )}
                    </div>
                  </Space>
                ) : null}
              </Card>

              <Card title="补货建议">
                <Form layout="vertical" onFinish={(values: RestockForm) => void loadRestock(values)}>
                  <Row gutter={16}>
                    <Col span={8}>
                      <Form.Item name="sku" label="SKU" rules={[{ required: true, message: "请填写 SKU" }]}>
                        <Input aria-label="补货 SKU" placeholder="例如 JM-001" />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="stock" label="库存">
                        <InputNumber aria-label="补货库存" style={{ width: "100%" }} />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="in_transit" label="在途">
                        <InputNumber aria-label="补货在途" style={{ width: "100%" }} />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="daily_sales" label="日均销量">
                        <InputNumber aria-label="补货日均销量" style={{ width: "100%" }} placeholder="留空视为数据缺失" />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="lead_time_days" label="备货周期">
                        <InputNumber aria-label="备货周期" style={{ width: "100%" }} min={1} />
                      </Form.Item>
                    </Col>
                  </Row>
                  <Button type="primary" htmlType="submit">
                    生成补货建议
                  </Button>
                </Form>

                {restock ? (
                  <div style={{ marginTop: 16 }}>
                    {restock.missing?.length ? (
                      <Alert
                        type="error"
                        showIcon
                        message="未给出补货量"
                        description={
                          <Space direction="vertical" size={4}>
                            <Space wrap>
                              <Typography.Text type="secondary">缺失项：</Typography.Text>
                              {(restock.missing ?? []).map((item) => (
                                <Tag key={item} color="red">
                                  {item}
                                </Tag>
                              ))}
                            </Space>
                            <Typography.Text>{restock.reason}</Typography.Text>
                          </Space>
                        }
                      />
                    ) : (
                      <Space direction="vertical" size={8}>
                        <Space wrap>
                          <Tag color="blue">建议补货量：{restock.suggestion}</Tag>
                          <Tag color="blue">可售天数：{restock.days_left}</Tag>
                        </Space>
                        <Typography.Paragraph>建议下单时间：{restock.suggest_at}</Typography.Paragraph>
                        <Typography.Paragraph>测算依据：{restock.reason}</Typography.Paragraph>
                      </Space>
                    )}
                  </div>
                ) : null}
              </Card>
            </Space>
          ),
        },
        {
          key: "finance",
          label: "财务与复盘",
          children: (
            <Space direction="vertical" size={16} style={{ width: "100%" }}>
              <Card title="单 SKU 利润核算">
                <Form layout="vertical" onFinish={(values: ProfitForm) => void calcProfit(values)}>
                  <Row gutter={16}>
                    <Col span={8}>
                      <Form.Item name="sku" label="SKU" rules={[{ required: true, message: "请填写 SKU" }]}>
                        <Input aria-label="利润 SKU" placeholder="例如 JM-001" />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="revenue" label="售价" rules={[{ required: true, message: "请填写售价" }]}>
                        <InputNumber aria-label="售价" style={{ width: "100%" }} />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="currency" label="币种" initialValue="USD">
                        <Input aria-label="币种" placeholder="例如 USD" />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="purchase" label="采购成本">
                        <InputNumber aria-label="采购成本" style={{ width: "100%" }} placeholder="留空视为缺失" />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="freight" label="头程">
                        <InputNumber aria-label="头程" style={{ width: "100%" }} placeholder="留空视为缺失" />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="commission" label="平台佣金">
                        <InputNumber aria-label="平台佣金" style={{ width: "100%" }} placeholder="留空视为缺失" />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="ad" label="广告">
                        <InputNumber aria-label="广告" style={{ width: "100%" }} placeholder="留空视为缺失" />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="return_loss" label="退货折损">
                        <InputNumber aria-label="退货折损" style={{ width: "100%" }} placeholder="留空视为缺失" />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="rate_note" label="汇率税率口径说明">
                        <Input aria-label="汇率税率口径说明" placeholder="例如 按 1 USD = 7.2 CNY 记账" />
                      </Form.Item>
                    </Col>
                  </Row>
                  <Button type="primary" htmlType="submit">
                    计算利润
                  </Button>
                </Form>

                {profit ? (
                  <div style={{ marginTop: 16 }}>
                    {profit.complete ? (
                      <Row gutter={16}>
                        <Col span={8}>
                          <Statistic
                            title="利润"
                            value={profit.profit ?? 0}
                            precision={2}
                            suffix={profit.currency}
                          />
                        </Col>
                        <Col span={8}>
                          <Statistic title="毛利率" value={profit.margin ?? 0} precision={1} suffix="%" />
                        </Col>
                        <Col span={8}>
                          <Statistic title="收入" value={profit.revenue} precision={2} suffix={profit.currency} />
                        </Col>
                      </Row>
                    ) : (
                      <Alert
                        type="error"
                        showIcon
                        message="未给出利润结论"
                        description={
                          <Space direction="vertical" size={4}>
                            <Space wrap>
                              <Typography.Text type="secondary">缺失成本项：</Typography.Text>
                              {(profit.missing_costs ?? []).map((item) => (
                                <Tag key={item} color="red">
                                  {item}
                                </Tag>
                              ))}
                            </Space>
                            <Typography.Text>补齐全部成本项后才会给出利润结论，不按默认值估算。</Typography.Text>
                          </Space>
                        }
                      />
                    )}
                    <div style={{ marginTop: 12 }}>
                      <Typography.Paragraph>成本明细：</Typography.Paragraph>
                      {Object.keys(profit.costs).length === 0 ? (
                        <Typography.Text type="secondary">暂无已填成本项</Typography.Text>
                      ) : (
                        <Space wrap>
                          {Object.entries(profit.costs).map(([name, value]) => (
                            <Tag key={name} color="blue">
                              {name} {value}
                            </Tag>
                          ))}
                        </Space>
                      )}
                    </div>
                    {profit.rate_note ? (
                      <Typography.Paragraph>汇率税率口径：{profit.rate_note}</Typography.Paragraph>
                    ) : null}
                    <Alert type="info" showIcon message={profit.note} />
                  </div>
                ) : null}
              </Card>

              <Card title="结算对账">
                <Form layout="vertical" onFinish={(values: SettlementForm) => void checkSettlement(values)}>
                  <Row gutter={16}>
                    <Col span={8}>
                      <Form.Item name="gross" label="收入">
                        <InputNumber aria-label="结算收入" style={{ width: "100%" }} />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="refund" label="退款">
                        <InputNumber aria-label="结算退款" style={{ width: "100%" }} />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="commission" label="佣金">
                        <InputNumber aria-label="结算佣金" style={{ width: "100%" }} />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="storage_fee" label="仓储费">
                        <InputNumber aria-label="结算仓储费" style={{ width: "100%" }} />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="ad_cost" label="广告费">
                        <InputNumber aria-label="结算广告费" style={{ width: "100%" }} />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="logistics" label="物流">
                        <InputNumber aria-label="结算物流" style={{ width: "100%" }} />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="expected_net" label="平台结算净额">
                        <InputNumber aria-label="平台结算净额" style={{ width: "100%" }} placeholder="留空则不做对平判断" />
                      </Form.Item>
                    </Col>
                  </Row>
                  <Button type="primary" htmlType="submit">
                    核对结算
                  </Button>
                </Form>

                {settlement ? (
                  <div style={{ marginTop: 16 }}>
                    <Space wrap>
                      <Tag color={settlement.matched === null ? "default" : settlement.matched ? "green" : "red"}>
                        {settlement.matched === null
                          ? "未提供平台结算净额"
                          : settlement.matched
                            ? "已对平"
                            : "未对平"}
                      </Tag>
                      <Tag color="blue">计算净额：{settlement.net}</Tag>
                    </Space>
                    <Table
                      style={{ marginTop: 12 }}
                      pagination={false}
                      rowKey="label"
                      dataSource={Object.entries(settlement.items).map(([label, value]) => ({ label, value }))}
                      columns={[
                        { title: "费用项", dataIndex: "label" },
                        { title: "金额", dataIndex: "value" },
                      ]}
                    />
                    {settlement.matched === false ? (
                      <Alert
                        style={{ marginTop: 12 }}
                        type="error"
                        showIcon
                        message={`差异值：${settlement.difference ?? 0}；${settlement.note}`}
                      />
                    ) : (
                      <Alert style={{ marginTop: 12 }} type="info" showIcon message={settlement.note} />
                    )}
                  </div>
                ) : null}
              </Card>

              <Card title="周复盘">
                <Form layout="vertical" onFinish={(values: WeeklyForm) => void loadWeeklyReview(values)}>
                  <Row gutter={16}>
                    <Col span={8}>
                      <Form.Item name="traffic" label="流量">
                        <InputNumber aria-label="周复盘流量" style={{ width: "100%" }} />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="conversion" label="转化率">
                        <InputNumber aria-label="周复盘转化率" style={{ width: "100%" }} />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="profit_margin" label="利润率">
                        <InputNumber aria-label="周复盘利润率" style={{ width: "100%" }} />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="stockout_skus" label="断货 SKU 数">
                        <InputNumber aria-label="周复盘断货 SKU 数" style={{ width: "100%" }} />
                      </Form.Item>
                    </Col>
                    <Col span={8}>
                      <Form.Item name="overstock_skus" label="积压 SKU 数">
                        <InputNumber aria-label="周复盘积压 SKU 数" style={{ width: "100%" }} />
                      </Form.Item>
                    </Col>
                  </Row>
                  <Button type="primary" htmlType="submit">
                    生成周复盘
                  </Button>
                </Form>

                {weekly ? (
                  <Space direction="vertical" size={12} style={{ width: "100%", marginTop: 16 }}>
                    <div>
                      <Typography.Paragraph strong>指标</Typography.Paragraph>
                      <Space wrap>
                        {Object.entries(weekly.metrics).map(([name, value]) => (
                          <Tag key={name} color="blue">
                            {name} {value}
                          </Tag>
                        ))}
                      </Space>
                    </div>
                    <div>
                      <Typography.Paragraph strong>结论</Typography.Paragraph>
                      <ul>
                        {(weekly.findings ?? []).map((item) => (
                          <li key={item}>{item}</li>
                        ))}
                      </ul>
                    </div>
                    <div>
                      <Typography.Paragraph strong>建议动作</Typography.Paragraph>
                      <ul>
                        {(weekly.actions ?? []).map((item) => (
                          <li key={item}>{item}</li>
                        ))}
                      </ul>
                    </div>
                  </Space>
                ) : null}
              </Card>
            </Space>
          ),
        },
      ]}
    />
  )
}
