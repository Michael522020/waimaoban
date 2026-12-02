/** 登录后的侧边导航。工作、能力和系统分三组，账号放在底部。 */

import {
  AppstoreOutlined,
  AuditOutlined,
  BookOutlined,
  ClockCircleOutlined,
  CommentOutlined,
  FundOutlined,
  MessageOutlined,
  RobotOutlined,
  SettingOutlined,
  SwapOutlined,
  TeamOutlined,
  ThunderboltOutlined,
  ToolOutlined,
} from "@ant-design/icons"
import { App, Button, Dropdown, Tag } from "antd"
import { useEffect, useState, type ReactNode } from "react"
import { Navigate, Outlet, useLocation, useNavigate } from "react-router-dom"

import { ApiError, listProfiles, switchProfile } from "../api"
import { useAuth } from "../auth"
import { roleLabel } from "../labels"
import { clearProduct, homePath, productLabel, productTitle, readProduct, writeProduct } from "../product"
import type { ProfileInfo } from "../types"

interface NavItem {
  key: string
  icon: ReactNode
  label: string
  group: "工作" | "能力" | "系统"
}

const items: NavItem[] = [
  { key: "/", icon: <MessageOutlined />, label: "聊天", group: "工作" },
  { key: "/trade", icon: <AuditOutlined />, label: "单证审核", group: "工作" },
  { key: "/trade-flow", icon: <SwapOutlined />, label: "外贸流程", group: "工作" },
  { key: "/board", icon: <AppstoreOutlined />, label: "业务看板", group: "工作" },
  { key: "/kuajing", icon: <FundOutlined />, label: "跨境", group: "工作" },
  { key: "/kuajing-flow", icon: <SwapOutlined />, label: "跨境流程", group: "工作" },
  { key: "/cron", icon: <ClockCircleOutlined />, label: "定时任务", group: "工作" },
  { key: "/experts", icon: <RobotOutlined />, label: "专家", group: "能力" },
  { key: "/skills", icon: <ToolOutlined />, label: "技能", group: "能力" },
  { key: "/kb", icon: <BookOutlined />, label: "知识库", group: "能力" },
  { key: "/channels", icon: <CommentOutlined />, label: "通道", group: "能力" },
  { key: "/models", icon: <ThunderboltOutlined />, label: "模型", group: "系统" },
  { key: "/users", icon: <TeamOutlined />, label: "用户", group: "系统" },
  { key: "/settings", icon: <SettingOutlined />, label: "设置", group: "系统" },
]

const groups = ["工作", "能力", "系统"] as const

export function AppLayout() {
  const navigate = useNavigate()
  const location = useLocation()
  const { account, logout } = useAuth()
  const { message } = App.useApp()
  const [product, setProduct] = useState(() => readProduct())
  const [profiles, setProfiles] = useState<ProfileInfo[]>([])
  const [remember, setRemember] = useState(true)

  useEffect(() => {
    let active = true
    void listProfiles()
      .then((items) => {
        if (active) {
          setProfiles(items)
        }
      })
      .catch(() => {
        // 工作台清单读不到时不阻断使用，仍可手动切换本地工作台
      })
    return () => {
      active = false
    }
  }, [])

  if (!product) {
    return <Navigate to="/login" replace />
  }
  // 工作台只影响菜单展示，不构成访问边界：直接输入另一侧的深链接仍然可用，
  // 切换器就在顶栏，用户随时可以切过去（对应红线：切换后资源全部可见）。
  const hidden = product === "trade" ? ["/kuajing", "/kuajing-flow"] : ["/trade", "/trade-flow", "/board"]
  const visible = items.filter((item) => !hidden.includes(item.key))
  const selected = visible.find((item) => item.key !== "/" && location.pathname.startsWith(item.key))?.key ?? "/"
  const chat = location.pathname === "/"
  const current = profiles.find((item) => item.id === product)

  async function changeProfile(next: string): Promise<void> {
    if (next === product) {
      return
    }
    try {
      await switchProfile(next, remember)
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : "工作台切换失败")
      return
    }
    writeProduct(next as "trade" | "kuajing")
    setProduct(next as "trade" | "kuajing")
    navigate(homePath(next as "trade" | "kuajing"), { replace: true })
    message.success("已切换工作台")
  }

  return (
    <div className="app-shell">
      <aside className="nav-rail" aria-label="主导航">
        <div className="nav-brand">
          <span className="nav-mark" aria-hidden>
            伴
          </span>
          <div>
            <div className="nav-title">{productTitle(product)}</div>
            <div className="nav-side">{productLabel(product)}</div>
          </div>
        </div>
        <nav className="nav-scroll">
          {groups.map((group) => (
            <div key={group} className="nav-group">
              <div className="nav-group-label">{group}</div>
              {visible
                .filter((item) => item.group === group)
                .map((item) => (
                  <button
                    key={item.key}
                    type="button"
                    className={item.key === selected ? "nav-item is-active" : "nav-item"}
                    aria-current={item.key === selected ? "page" : undefined}
                    onClick={() => navigate(item.key)}
                  >
                    <span className="nav-item-icon" aria-hidden>
                      {item.icon}
                    </span>
                    {item.label}
                  </button>
                ))}
            </div>
          ))}
        </nav>
        <div className="nav-account">
          <span className="nav-avatar" aria-hidden>
            {(account?.username ?? "用").slice(0, 1)}
          </span>
          <div className="nav-account-text">
            <div className="nav-account-name">{account?.username ?? ""}</div>
            <div className="nav-account-role">{account ? roleLabel(account.role) : ""}</div>
          </div>
          <Button
            type="text"
            aria-label="退出登录"
            onClick={() => {
              logout()
              clearProduct()
              navigate("/login", { replace: true })
            }}
          >
            退出
          </Button>
        </div>
      </aside>
      <main className={chat ? "page-body page-body-chat" : "page-body"}>
        {chat ? null : (
          <div className="page-topbar">
            <Dropdown
              menu={{
                selectedKeys: [product],
                items: profiles.map((item) => ({
                  key: item.id,
                  label: (
                    <div className="profile-menu-item">
                      <div className="profile-menu-name">
                        {item.name}
                        {item.id === product ? <Tag color="blue">当前</Tag> : null}
                      </div>
                      <div className="profile-menu-desc">{item.description}</div>
                    </div>
                  ),
                })),
                onClick: ({ key }) => void changeProfile(key),
              }}
              trigger={["click"]}
            >
              <Button aria-label="切换工作台" className="profile-switcher">
                <SwapOutlined aria-hidden />
                <span>{current?.name ?? productTitle(product)}</span>
              </Button>
            </Dropdown>
            <label className="profile-remember">
              <input
                type="checkbox"
                aria-label="记住我的选择"
                checked={remember}
                onChange={(event) => setRemember(event.target.checked)}
              />
              记住我的选择
            </label>
          </div>
        )}
        <Outlet />
      </main>
    </div>
  )
}
