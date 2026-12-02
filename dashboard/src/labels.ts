/** 密码强度与界面上的状态文案。 */

export function passwordProblem(password: string): string | null {
  const bytes = new TextEncoder().encode(password).length
  if (bytes > 72) {
    return "密码不能超过 72 个字节"
  }
  if (password.length < 8 || !/[A-Za-z]/.test(password) || !/\d/.test(password)) {
    return "密码至少 8 位，且必须同时包含字母和数字"
  }
  return null
}

export function roleLabel(role: string): string {
  if (role === "admin") {
    return "管理员"
  }
  if (role === "user") {
    return "普通用户"
  }
  return role
}

export function expertStatus(status: string): string {
  if (status === "active") {
    return "使用中"
  }
  if (status === "disabled") {
    return "已停用"
  }
  if (status === "created") {
    return "已创建"
  }
  return status
}

export function memoryKind(kind: string): string {
  if (kind === "fact") {
    return "事实"
  }
  if (kind === "preference") {
    return "偏好"
  }
  if (kind === "event") {
    return "事件"
  }
  return kind
}

export function providerLabel(provider: string): string {
  if (provider === "openai_compatible") {
    return "OpenAI 兼容"
  }
  if (provider === "ollama") {
    return "Ollama"
  }
  return provider
}

export function ingestStatus(status: string): string {
  if (status === "pending") {
    return "等待摄取"
  }
  if (status === "running") {
    return "正在摄取"
  }
  if (status === "done") {
    return "已完成"
  }
  if (status === "failed") {
    return "摄取失败"
  }
  return status
}

export function mcpStatus(status: string): string {
  if (status === "configuring") {
    return "未连接"
  }
  if (status === "connecting") {
    return "正在连接"
  }
  if (status === "connected") {
    return "已连接"
  }
  if (status === "reconnecting") {
    return "正在重连"
  }
  if (status === "disabled") {
    return "已停用"
  }
  return status
}

export function formatTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return value
  }
  return date.toLocaleString("zh-CN", { hour12: false })
}
