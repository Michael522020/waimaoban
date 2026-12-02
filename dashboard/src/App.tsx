/** 控制台路由。 */

import { App as AntApp, ConfigProvider, theme } from "antd"
import zhCN from "antd/locale/zh_CN"
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom"

import { AuthProvider, RequireAuth } from "./auth"
import { AppLayout } from "./layout/AppLayout"
import { BoardPage } from "./pages/BoardPage"
import { ChannelsPage } from "./pages/ChannelsPage"
import { ChatPage } from "./pages/ChatPage"
import { CronPage } from "./pages/CronPage"
import { ExpertsPage } from "./pages/ExpertsPage"
import { KuajingFlowPage } from "./pages/KuajingFlowPage"
import { KuajingPage } from "./pages/KuajingPage"
import { KnowledgePage } from "./pages/KnowledgePage"
import { LoginPage } from "./pages/LoginPage"
import { ModelsPage } from "./pages/ModelsPage"
import { SettingsPage } from "./pages/SettingsPage"
import { SkillsPage } from "./pages/SkillsPage"
import { TradeFlowPage } from "./pages/TradeFlowPage"
import { TradePage } from "./pages/TradePage"
import { UsersPage } from "./pages/UsersPage"

export function App() {
  return (
    <ConfigProvider
      locale={zhCN}
      button={{ autoInsertSpace: false }}
      modal={{ closable: { "aria-label": "关闭" } }}
      theme={{
        algorithm: theme.defaultAlgorithm,
        token: {
          colorPrimary: "#0052d9",
          colorInfo: "#0052d9",
          colorText: "#1d2129",
          colorTextSecondary: "#4e5969",
          colorBorder: "#e5e6eb",
          colorBgLayout: "#f5f7fa",
          borderRadius: 10,
          fontFamily: '"PingFang SC","Microsoft YaHei","Noto Sans SC",sans-serif',
        },
        components: {
          Button: { controlHeight: 36, primaryShadow: "none" },
          Card: { borderRadiusLG: 16 },
          Input: { activeShadow: "0 0 0 2px rgba(0, 82, 217, 0.12)" },
        },
      }}
    >
      <AntApp>
        <AuthProvider>
          <BrowserRouter>
            <Routes>
              <Route path="/login" element={<LoginPage />} />
              <Route
                element={
                  <RequireAuth>
                    <AppLayout />
                  </RequireAuth>
                }
              >
                <Route path="/" element={<ChatPage />} />
                <Route path="/experts" element={<ExpertsPage />} />
                <Route path="/models" element={<ModelsPage />} />
                <Route path="/kb" element={<KnowledgePage />} />
                <Route path="/skills" element={<SkillsPage />} />
                <Route path="/channels" element={<ChannelsPage />} />
                <Route path="/trade" element={<TradePage />} />
                <Route path="/trade-flow" element={<TradeFlowPage />} />
                <Route path="/board" element={<BoardPage />} />
                <Route path="/kuajing" element={<KuajingPage />} />
                <Route path="/kuajing-flow" element={<KuajingFlowPage />} />
                <Route path="/cron" element={<CronPage />} />
                <Route path="/users" element={<UsersPage />} />
                <Route path="/settings" element={<SettingsPage />} />
              </Route>
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </BrowserRouter>
        </AuthProvider>
      </AntApp>
    </ConfigProvider>
  )
}
