/** 与已实现接口对应的数据结构。 */

export interface Account {
  id: string
  username: string
  role: "admin" | "user"
  created_at: string
}

export interface Persona {
  id: string
  name: string
  summary: string
  category?: string
}

export interface Expert {
  id: string
  name: string
  persona: string
  persona_name: string
  model_id: string | null
  soul_md: string
  status: string
  shared: boolean
  owner_id: string
  owned_by_me: boolean
  created_at: string
  updated_at: string
}

export interface ModelInfo {
  id: string
  provider: string
  base_url: string
  model_name: string
  has_api_key: boolean
  input_tokens: number
  output_tokens: number
  created_at: string
}

export interface UsageInfo {
  models: {
    id: string
    model_name: string
    provider: string
    input_tokens: number
    output_tokens: number
    total_tokens: number
  }[]
  input_tokens: number
  output_tokens: number
  total_tokens: number
}

export interface SessionInfo {
  id: string
  expert_id: string
  user_id: string
  owned_by_me: boolean
  title: string
  created_at: string
}

export interface HistoryMessage {
  id: string
  role: string
  content: string
  status: string
  tool_calls: { name?: string; args?: unknown; call_id?: string }[]
  refs: unknown
  created_at: string
}

export interface MemoryItem {
  id: string
  content: string
  kind: string
  created_at: string
}

export interface KnowledgeBase {
  id: string
  name: string
  shared: boolean
  embedding_model_id: string
  embed_dim: number
  owned_by_me: boolean
  created_at: string
}

export interface KbDoc {
  id: string
  kb_id: string
  filename: string
  status: string
  job_id: string
  error: string
  created_at: string
  duplicate?: boolean
  message?: string
}

export interface KbHit {
  kb_id: string
  doc: string
  chunk: number
  quote: string
  score: number
}

export interface McpToolInfo {
  name: string
  public_name: string
  description: string
}

export interface McpServerInfo {
  id: string
  name: string
  transport: string
  command: string
  args: string[]
  url: string
  enabled: boolean
  require_approval: boolean
  status: string
  last_error: string
  has_credential: boolean
  expert_ids: string[]
  tools: McpToolInfo[]
  created_at: string
}

export interface SkillInfo {
  id: string
  name: string
  description: string
  line?: string
  enabled: boolean
  expert_scope: string | null
  created_at: string
  warnings?: string[]
}

export interface ToolUse {
  name: string
  args: unknown
  waiting: boolean
  approvalId?: string
}

export interface SourceRef {
  doc: string
  chunk?: number
  quote?: string
}

export interface CronJob {
  id: string
  expert_id: string
  name: string
  expr: string
  prompt: string
  enabled: boolean
  next_run: string
  last_error: string
  created_at: string
}

export interface CronPreview {
  confirmed: false
  expr: string
  name: string
  prompt: string
  explanation: string
}

export interface AppNotification {
  id: string
  job_id: string
  expert_id: string
  title: string
  body: string
  level: "info" | "error"
  created_at: string
}

export interface Bubble {
  id: string
  role: string
  content: string
  tools: ToolUse[]
  refs: SourceRef[]
  error?: string
  streaming: boolean
}

export interface ChannelInfo {
  id: string
  type: string
  expert_id: string
  status: string
  last_error: string
  fail_count: number
  has_credential: boolean
  notice: string
}

export interface DocFinding {
  code: string
  severity: string
  source: string
  clause: string
  message: string
  suggestion: string
}

export interface ProfileCapability {
  key: string
  label: string
}

export interface ProfileInfo {
  id: string
  name: string
  description: string
  icon: string
  color: string
  installed: boolean
  capabilities: ProfileCapability[]
  default_personas: string[]
  default_skill_packages: string[]
}
