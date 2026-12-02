/** 带登录态的请求。401 时清掉令牌并回到登录页。 */

import type { Account, ProfileInfo } from "./types"

export const TOKEN_KEY = "waimaoban.access_token"

export class ApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(message: string, status: number, code: string) {
    super(message)
    this.name = "ApiError"
    this.status = status
    this.code = code
  }
}

type UnauthorizedHandler = () => void

function defaultUnauthorized(): void {
  localStorage.removeItem(TOKEN_KEY)
  if (!window.location.pathname.startsWith("/login")) {
    window.location.assign("/login")
  }
}

let onUnauthorized: UnauthorizedHandler = defaultUnauthorized

export function setUnauthorizedHandler(handler: UnauthorizedHandler): void {
  onUnauthorized = handler
}

export function resetUnauthorizedHandler(): void {
  onUnauthorized = defaultUnauthorized
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token)
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY)
}

export function notifyUnauthorized(): void {
  onUnauthorized()
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await request(path, init)
  return (await readJson(response)) as T
}

export async function apiText(path: string): Promise<string> {
  const response = await request(path)
  return response.text()
}

export async function login(
  username: string,
  password: string,
  profile?: string,
): Promise<void> {
  const response = await request("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password, ...(profile ? { profile } : {}) }),
  })
  const body = (await readJson(response)) as { access_token?: string }
  if (!body.access_token) {
    throw new ApiError("登录失败", response.status, "unauthorized")
  }
  setToken(body.access_token)
}

export async function listProfiles(): Promise<ProfileInfo[]> {
  const body = await api<{ items: ProfileInfo[] }>("/api/profiles")
  return body.items
}

export async function switchProfile(profile: string, remember: boolean): Promise<void> {
  await api("/api/auth/profile", {
    method: "PUT",
    body: JSON.stringify({ profile, remember }),
  })
}

export async function currentAccount(): Promise<Account> {
  return api<Account>("/api/auth/me")
}

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (token) {
    headers.set("Authorization", `Bearer ${token}`)
  }
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json")
  }
  const response = await fetch(path, { ...init, headers })
  if (response.status === 401 && !path.endsWith("/auth/login")) {
    onUnauthorized()
    throw new ApiError("未登录或登录已过期", 401, "unauthorized")
  }
  if (!response.ok) {
    const body = await readJson(response.clone())
    throw new ApiError(textField(body, "message", "请求失败"), response.status, textField(body, "code", "error"))
  }
  return response
}

async function readJson(response: Response): Promise<unknown> {
  const text = await response.text()
  if (!text) {
    return {}
  }
  try {
    return JSON.parse(text) as unknown
  } catch {
    return { message: "请求失败" }
  }
}

function textField(body: unknown, key: string, fallback: string): string {
  if (body && typeof body === "object" && key in body) {
    const value = (body as Record<string, unknown>)[key]
    if (typeof value === "string" && value) {
      return value
    }
  }
  return fallback
}
