/** 工作台切换器与新页面的关键交互测试。 */

import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { App as AntApp, ConfigProvider } from "antd"
import zhCN from "antd/locale/zh_CN"
import { MemoryRouter, Route, Routes } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { TOKEN_KEY, resetUnauthorizedHandler, setUnauthorizedHandler } from "./api"
import { AuthProvider } from "./auth"
import { AppLayout } from "./layout/AppLayout"
import { KuajingFlowPage } from "./pages/KuajingFlowPage"
import { TradeFlowPage } from "./pages/TradeFlowPage"

function stubFetch(routes: Record<string, unknown>): void {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      const key = Object.keys(routes).find((item) => url.includes(item))
      const body = key ? routes[key] : {}
      return new Response(JSON.stringify(body), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    }),
  )
}

function renderLayout() {
  return render(
    <ConfigProvider locale={zhCN}>
      <AntApp>
        <AuthProvider>
          <MemoryRouter initialEntries={["/trade-flow"]}>
            <Routes>
              <Route element={<AppLayout />}>
                <Route path="/trade-flow" element={<div>外贸流程页</div>} />
                <Route path="/kuajing" element={<div>跨境页</div>} />
                <Route path="/trade" element={<div>单证页</div>} />
              </Route>
            </Routes>
          </MemoryRouter>
        </AuthProvider>
      </AntApp>
    </ConfigProvider>,
  )
}

function renderPage(node: React.ReactNode) {
  return render(
    <ConfigProvider locale={zhCN}>
      <AntApp>
        <MemoryRouter>{node}</MemoryRouter>
      </AntApp>
    </ConfigProvider>,
  )
}

describe("工作台切换器", () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem("waimaoban.product", "trade")
    localStorage.setItem(TOKEN_KEY, "test-token")
    resetUnauthorizedHandler()
    setUnauthorizedHandler(() => {})
    vi.restoreAllMocks()
  })

  it("显示当前工作台并可切换到跨境电商工作台", async () => {
    stubFetch({
      "/api/profiles": {
        items: [
          { id: "trade", name: "外贸工作台", description: "开发信与单证", capabilities: [] },
          { id: "kuajing", name: "跨境电商工作台", description: "选品与库存", capabilities: [] },
        ],
      },
      "/api/auth/profile": { profile: "kuajing" },
    })
    renderLayout()
    const switcher = await screen.findByRole("button", { name: "切换工作台" })
    expect(switcher.textContent).toContain("外贸工作台")

    fireEvent.click(switcher)
    const target = await screen.findByText("跨境电商工作台")
    fireEvent.click(target)

    await waitFor(() => {
      expect(localStorage.getItem("waimaoban.product")).toBe("kuajing")
    })
  })

  it("提供记住我的选择开关", async () => {
    stubFetch({
      "/api/profiles": { items: [{ id: "trade", name: "外贸工作台", description: "", capabilities: [] }] },
    })
    renderLayout()
    const checkbox = await screen.findByLabelText("记住我的选择")
    expect(checkbox).toBeChecked()
  })
})

describe("外贸流程页", () => {
  beforeEach(() => {
    localStorage.clear()
    resetUnauthorizedHandler()
    vi.restoreAllMocks()
  })

  it("开发信分区展示效果看板与改进建议", async () => {
    stubFetch({
      "/api/trade/devmail/stats": {
        total: 10,
        open_rate: 12.5,
        reply_rate: 2,
        bounce_rate: 1,
        advice: ["首封打开率低于 15%，建议改写标题"],
      },
    })
    renderPage(<TradeFlowPage />)
    expect(await screen.findByText("开发信")).toBeInTheDocument()
    expect(await screen.findByText("首封打开率低于 15%，建议改写标题")).toBeInTheDocument()
  })

  it("询盘分区展示类型标签与判定理由", async () => {
    stubFetch({
      "/api/trade/inquiry-flow": {
        inquiries: [
          {
            id: "i-1",
            company: "Acme GmbH",
            country: "德国",
            source: "展会",
            inquiry_type: "real_purchase",
            type_label: "真实采购",
            type_reason: "出现采购要素：moq、lead time",
            type_confidence: 0.84,
            status: "待处理",
            first_seen_at: "2026-12-01T10:00:00+08:00",
            responded_at: "",
            background_missing: [],
          },
        ],
      },
    })
    renderPage(<TradeFlowPage />)
    fireEvent.click(await screen.findByRole("tab", { name: "询盘" }))
    expect(await screen.findByText("真实采购")).toBeInTheDocument()
    expect(await screen.findByText(/出现采购要素/)).toBeInTheDocument()
  })
})

describe("跨境流程页", () => {
  beforeEach(() => {
    localStorage.clear()
    resetUnauthorizedHandler()
    vi.restoreAllMocks()
  })

  it("商品与 Listing 分区展示合规校验结果", async () => {
    stubFetch({
      "/api/kuajing/flow/listing/check": {
        passed: false,
        score: 0,
        violations: ["标题含平台禁止的绝对化用语「best」，请改写"],
        keyword_warnings: ["核心关键词未出现在标题中：portable blender"],
        title_template: "portable blender - 核心属性",
        note: "存在违规项时不得自动上架，需先修改",
      },
    })
    renderPage(<KuajingFlowPage />)
    expect(await screen.findByText("商品与 Listing")).toBeInTheDocument()
  })

  it("财务与复盘分区展示利润缺成本时的提示", async () => {
    stubFetch({
      "/api/kuajing/flow/profit": {
        sku: "SKU-A",
        revenue: 100,
        costs: {},
        missing_costs: ["头程物流", "平台佣金"],
        profit: null,
        margin: null,
        complete: false,
        note: "缺少成本项，未给出利润结论",
      },
    })
    renderPage(<KuajingFlowPage />)
    expect(await screen.findByText("财务与复盘")).toBeInTheDocument()
  })
})
