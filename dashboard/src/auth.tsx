/** 登录态：启动时用本地令牌换取当前用户。 */

import { Spin } from "antd"
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react"
import { Navigate, useLocation } from "react-router-dom"

import { ApiError, clearToken, currentAccount, getToken } from "./api"
import type { Account } from "./types"

interface AuthState {
  account: Account | null
  ready: boolean
  refresh: () => Promise<void>
  logout: () => void
}

const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [account, setAccount] = useState<Account | null>(null)
  const [ready, setReady] = useState(false)

  async function refresh(): Promise<void> {
    if (!getToken()) {
      setAccount(null)
      setReady(true)
      return
    }
    try {
      setAccount(await currentAccount())
    } catch (error) {
      // 凭据失效（401）才清除本地令牌；网络抖动等其他错误不清，避免误登出。
      if (error instanceof ApiError && error.status === 401) {
        clearToken()
      }
      setAccount(null)
    } finally {
      setReady(true)
    }
  }

  useEffect(() => {
    void refresh()
  }, [])

  const value = useMemo(
    () => ({
      account,
      ready,
      refresh,
      logout: () => {
        clearToken()
        setAccount(null)
      },
    }),
    [account, ready],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthState {
  const value = useContext(AuthContext)
  if (!value) {
    throw new Error("登录状态尚未就绪")
  }
  return value
}

export function RequireAuth({ children }: { children: ReactNode }) {
  const { account, ready } = useAuth()
  const location = useLocation()
  if (!ready) {
    return <Spin aria-label="正在加载" />
  }
  if (!account) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }
  return children
}
