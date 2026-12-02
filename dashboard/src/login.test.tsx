import { fireEvent, render, screen } from "@testing-library/react"
import { App as AntApp, ConfigProvider } from "antd"
import zhCN from "antd/locale/zh_CN"
import { MemoryRouter, Route, Routes } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { TOKEN_KEY, resetUnauthorizedHandler, setUnauthorizedHandler } from "./api"
import { readProduct } from "./product"
import { AuthProvider } from "./auth"
import { LoginPage } from "./pages/LoginPage"

function renderLogin() {
  return render(
    <ConfigProvider locale={zhCN}>
      <AntApp>
        <AuthProvider>
          <MemoryRouter initialEntries={["/login"]}>
            <Routes>
              <Route path="/login" element={<LoginPage />} />
              <Route path="/" element={<div>聊天页</div>} />
              <Route path="/trade" element={<div>外贸工作台</div>} />
              <Route path="/kuajing" element={<div>跨境工作台</div>} />
            </Routes>
          </MemoryRouter>
        </AuthProvider>
      </AntApp>
    </ConfigProvider>,
  )
}

describe("登录", () => {
  beforeEach(() => {
    localStorage.clear()
    resetUnauthorizedHandler()
    vi.restoreAllMocks()
  })

  it("空表单和弱密码显示中文校验", async () => {
    renderLogin()
    fireEvent.click(screen.getByRole("button", { name: "登录" }))
    expect(await screen.findByText("请选择工作台")).toBeInTheDocument()
    fireEvent.click(screen.getByRole("radio", { name: "外贸工作台" }))
    fireEvent.click(screen.getByRole("button", { name: "登录" }))
    expect(await screen.findByText("请输入用户名")).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText("用户名"), { target: { value: "admin" } })
    fireEvent.change(screen.getByLabelText("密码"), { target: { value: "short" } })
    fireEvent.click(screen.getByRole("button", { name: "登录" }))
    expect(await screen.findByText("密码至少 8 位，且必须同时包含字母和数字")).toBeInTheDocument()
  })

  it("登录成功后进入所选工作台", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.endsWith("/auth/login")) {
          return new Response(JSON.stringify({ access_token: "token-1", expires_in: 86400 }), { status: 200 })
        }
        return new Response(
          JSON.stringify({ id: "u1", username: "admin", role: "admin", created_at: "2026-01-01T00:00:00Z" }),
          { status: 200 },
        )
      }),
    )
    renderLogin()
    fireEvent.click(screen.getByRole("radio", { name: "跨境电商工作台" }))
    fireEvent.change(screen.getByLabelText("用户名"), { target: { value: "admin" } })
    fireEvent.change(screen.getByLabelText("密码"), { target: { value: "Admin1234" } })
    fireEvent.click(screen.getByRole("button", { name: "登录" }))
    expect(await screen.findByText("跨境工作台")).toBeInTheDocument()
    expect(localStorage.getItem(TOKEN_KEY)).toBe("token-1")
    expect(readProduct()).toBe("kuajing")
  })

  it("接口返回 401 时清除令牌", async () => {
    localStorage.setItem(TOKEN_KEY, "expired")
    let redirected = false
    setUnauthorizedHandler(() => {
      redirected = true
      localStorage.removeItem(TOKEN_KEY)
    })
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ code: "unauthorized", message: "未登录或登录已过期" }), { status: 401 })))
    const { api } = await import("./api")
    await expect(api("/api/experts")).rejects.toThrow("未登录或登录已过期")
    expect(redirected).toBe(true)
    expect(localStorage.getItem(TOKEN_KEY)).toBeNull()
  })
})
