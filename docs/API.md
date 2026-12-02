# 外贸伴（WaiMaoBan）API 文档 v2.0

> 版本：**v2.0** | 日期：2026-11-25 | 作者：Michael（张子乐）
> 定位：跑在自己电脑上的"外贸版 WorkBuddy"的对外接口契约。
> 上位文档：`docs/PRD.md`（要什么）> `docs/技术方案.md`（怎么做）> `docs/CONTRACT.md`（模块间怎么配合）> **本文（对外接口）**〔CONTRACT §0.1〕。
> 技术依据：`docs/参考-Octop源码实证.md`（Octop v1.0.3b7 源码实证，17 节）。引用记号：〔§N〕= 实证第 N 节；〔外贸伴决策〕= 我们自己的设计选择。
> **本文与其它文档同源**：错误封套、WebSocket 事件名与关闭码、租约字段名、审批决策类型、表名、路径前缀均与技术方案 / CONTRACT 完全一致；出现分歧以技术方案与 CONTRACT 为准。

---

## 0. 速览

| 项 | 约定 |
|---|---|
| 基础路径 | `/api`（全部业务端点统一在此前缀下，无第二个前缀） |
| 鉴权 | `Authorization: Bearer <JWT>`；WebSocket 走 `?token=` query |
| JWT | HS256，`purpose` 必填（access / mfa / reauth），缺失即拒〔§3；CONTRACT F-07〕 |
| 密码哈希 | Argon2id〔§3 `infra/users/password.py:10`〕 |
| 错误封套 | `{"error":{"code","message","details"}}`（v2 变更，见 §1.3） |
| 成功响应 | **无强制封套**：直接返回对象或分页结构 |
| 分页结构 | `{"items","total","page","page_size"}` |
| 时间格式 | ISO 8601 带时区，如 `2026-11-25T14:30:00+08:00` |
| 聊天主通道 | `WS /api/agents/{agent_id}/chat/ws?token=<jwt>` |
| SSE 辅助 | 仅 2 处：审批恢复、轨迹事件流〔§4〕 |
| 审批单 | 落库 `approvals` 表，`pending_id` 为 **UUID4**，四态 `pending/approved/rejected/expired` |
| 租约 | cron：`run_lease_owner/token/until`；channel：`runtime_lease_owner/token/until` + `runtime_generation` |
| 语言 | 用户可见文案一律简体中文（NFR-05） |

**接口域一览**

| 域 | 前缀 | 章节 |
|---|---|---|
| 认证与用户 | `/api/auth` `/api/users` `/api/user-groups` | §2 |
| 专家 | `/api/agents` `/api/personas` `/api/published-experts` | §3 |
| 外贸与跨境垂直能力 | `/api/trade` `/api/kuajing` | §3.6 |
| 模型服务商 | `/api/providers` | §4 |
| 会话与聊天 | `/api/sessions` `/api/threads` `/api/messages` + WS + SSE | §5 |
| 审批 | `/api/approvals` | §6 |
| 记忆与技能 | `/api/agents/{agent_id}/memories` `/api/skills` `/api/skill-market` | §7 |
| 知识库 | `/api/knowledge-bases` | §8 |
| 通道 | `/api/channels` | §9 |
| 定时任务 | `/api/cron-jobs` | §10 |
| 连接器与 MCP | `/api/connectors` `/api/mcp-servers` | §11 |
| 审计与用量 | `/api/audit-logs` `/api/usage` `/api/security/policy` | §12 |
| 备份与运维 | `/api/backups` `/api/health` | §13 |

---

## 1. 通用约定

### 1.1 基础路径与请求头

- 所有业务端点前缀为 **`/api`**。Web 控制台静态资源挂载在根路径，不属于 API。
- 请求体默认 `Content-Type: application/json`；文件上传用 `multipart/form-data`；导出用 `text/plain` 或二进制流。
- 鉴权请求头：`Authorization: Bearer <access_token>`。
- 语言请求头：`Accept-Language`，默认 `zh-CN`（见 §1.3.4）。

### 1.2 鉴权豁免路径

以下路径**不要求** Bearer 令牌，且必须在服务端豁免清单中显式登记〔§3 `api/deps.py:40-74`；技术方案 §9.4〕：

| 豁免前缀 | 说明 |
|---|---|
| `/api/setup` | 首次安装向导（建管理员、选模型） |
| `/api/health` | 健康检查 |
| `/api/i18n` | 后端文案资源 |
| `/api/connectors/oauth-callback` | OAuth 回调（浏览器重定向，无 Authorization 头） |
| `/api/internal-mcp` | 内部 MCP 回调 |
| `/api/downloads` | 带一次性签名的文件下载 |

除以上前缀与逐条登记的精确路径外，**一律要求鉴权**（禁止"默认放行"）。

### 1.3 统一错误封套

#### 1.3.1 结构（v2 变更）

v1 使用 `{"code","message"}`，**v2 统一为嵌套封套**〔§4 `infra/errors.py:397`；CONTRACT §4.2〕：

```json
{
  "error": {
    "code": "AGENT_NOT_FOUND",
    "message": "专家不存在或已被删除",
    "details": {}
  }
}
```

| 字段 | 类型 | 约定 |
|---|---|---|
| `error.code` | string | **大写下划线常量**，资源在前、状态在后（`AGENT_NOT_FOUND` / `KB_DOCUMENT_NOT_READY`）〔技术方案 §18.2〕 |
| `error.message` | string | **恒为简体中文**，面向外贸业务员而非开发者〔CONTRACT §4.4〕 |
| `error.details` | object | 可选补充信息；**不得含**路径、SQL、token、provider 原始报文、traceback |

> ⚠️ **禁止裸 `HTTPException`**：任何 router 都不得直接 `raise HTTPException(...)`，否则会产出 `{"detail": ...}` 的不一致形态〔§4；坑 #19；CONTRACT §4.2〕。只抛业务异常（`AuthError` / `ConfigError` / `LLMError` / `ToolDeniedError` / `ApprovalTimeoutError` / `StorageError` / `ChannelError`），由全局 exception handler 统一封套。**JWT 中间件直接返回 `JSONResponse`、绕过 exception handler，因此必须自行构造同构封套**〔§4 `api/middleware/jwt_auth.py:64`〕。

#### 1.3.2 异常族 → 线上 code → HTTP 状态

| 业务异常 | 线上 `code` | HTTP | 典型触发 |
|---|---|---|---|
| `AuthError` | `UNAUTHORIZED` / `FORBIDDEN` / `TOKEN_EXPIRED` / `TOKEN_INVALID` / `TOKEN_PURPOSE_INVALID` / `TOKEN_VERSION_MISMATCH` | 401 / 403 | token 无效、purpose 不符、越权 |
| `ConfigError` | `CONFIG_ERROR` / `VALIDATION_ERROR` / `CRON_TRIGGER_INVALID` / `CRON_NATURAL_PARSE_FAILED` | 400 / 422 | 参数非法、状态机拒绝 |
| `LLMError` | `LLM_ERROR` / `PROVIDER_KEY_INVALID` | 502 / 401 | 上游模型失败 |
| `LLMRateLimitError` | `LLM_RATE_LIMITED` | 429 | 上游限流 |
| `LLMProtocolError` | `LLM_PROTOCOL_ERROR` / `EMBEDDING_RESULT_INVALID` | 502 | 响应格式不合法 |
| `ToolDeniedError` | `TOOL_GUARD_BLOCKED` / `PATH_ESCAPE_BLOCKED` / `TOOL_NOT_FOUND` / `TOOL_DISABLED` | 403 / 404 | 护栏命中、路径越界、工具不可用 |
| `ApprovalTimeoutError` | `APPROVAL_TIMEOUT` | 403 | 审批超时（**按拒绝处理**） |
| `StorageError` | `STORAGE_ERROR` / `BACKUP_RESTORE_FAILED` | 500 | 控制面库故障 |
| `ChannelError` | `CHANNEL_ERROR` / `CHANNEL_RATE_LIMITED` / `CHANNEL_CREDENTIAL_INVALID` | 400 / 429 / 403 | 通道不可用、限流 |
| 未分类异常 | `INTERNAL_ERROR` | 500 | 兜底；**不暴露 traceback** |

#### 1.3.3 HTTP 状态映射规则

| 语义 | HTTP | 说明 |
|---|---|---|
| 未登录 / token 无效 / purpose 不符 / 版本号不符 | **401** | 一律走封套，不返回 403 |
| 无权限 / 越权 / 安全策略拒绝 | **403** | 含 WS `close(4003)` |
| 资源不存在 | **404** | |
| 语义参数非法（业务判定失败） | **400** | `ConfigError` 家族 |
| 结构校验失败（请求体字段级） | **422** | FastAPI / Pydantic 校验；参数超出枚举、范围 |
| 状态冲突（重复、并发占用） | **409** | |
| 载荷过大 | **413** | |
| 登录锁定 / 限流 | **429** | 登录锁定**统一 429**（对齐实现，规避坑 #20；§3 `infra/errors.py:200`） |
| 上游模型错误 | **502** | |
| 定时任务超时 | **504** | |
| 内部错误 | **500** | |

#### 1.3.4 文案本地化

- `message` **恒为简体中文**（NFR-05）。
- 服务端按 `Accept-Language` 选择文案包；**当前仅内置 `zh-CN`**，未登记的语言回退 `zh-CN`〔§4 `OctopError.to_envelope(locale=...)`；技术方案 §18.4〕。
- `code` 是**稳定英文机读标识**，是前后端契约，发布后**不得改名、不得复用**〔CONTRACT §7.3.3〕。
- 原始异常（traceback、provider 原始报文）**只进日志，不进响应**〔CONTRACT §4.2〕。

#### 1.3.5 错误码总表位置

完整错误码表（100+ 条，含 fail-closed 清单对照）见 **§14**；速查表见 §15.1。

### 1.4 分页、排序、过滤

**列表端点统一返回**：

```json
{
  "items": [],
  "total": 128,
  "page": 1,
  "page_size": 20
}
```

| 参数 | 类型 | 默认 | 约束 |
|---|---|---|---|
| `page` | int | `1` | ≥ 1 |
| `page_size` | int | `20` | 1..100；越界 → `PAGINATION_INVALID` |
| `sort` | string | 端点自定 | 见下表 |
| `order` | string | `desc` | `asc` / `desc` |
| `q` | string | — | 关键词过滤（全文检索类端点） |

| 端点族 | 可用 `sort` |
|---|---|
| 专家 / 知识库 / 通道 / 定时任务 | `created_at` / `name` / `updated_at` |
| 消息 / 审计日志 / 用量明细 | `created_at` / `ts` |
| 审批单 | `created_at` / `expires_at` |
| 记忆 | `created_at` |

过滤参数按资源域给出，见各章节。**服务端不做"任意字段排序"**：未登记的 `sort` 值一律 422。

### 1.5 资源与数据表对照

API 资源名 → v2 canonical 表名〔技术方案 §6.1〕。表内除下表列出字段外，另有 `created_at` / `updated_at` 等审计列（以迁移脚本为准）。

| API 资源 | 表 | 关键字段（与请求/响应同名） |
|---|---|---|
| 用户 | `users` | `id, username, role, display_name, disabled, locale, email, permissions, role_name, avatar_icon, mfa_version, password_version, last_login_at` |
| 专家 | `agents` | `id, agent_id, user_id, name, description, persona_mbti, default_model, system_prompt, enabled, config_json, last_state, last_error, icon, template_name, is_shared, kind, color, skill_package_ids, published_expert_id, welcome_message, knowledge_base_ids, mcp_servers` |
| 会话 | `sessions` | `id, session_key, agent_id, user_id, channel_type, chat_type, thread_id, unread_count, channel_id, channel_subject_id, channel_metadata` |
| 线程 | `threads` | `id, thread_id, agent_id, user_id, title, pinned, last_active, artifacts, model_ref, conversation_mode, contributed, hitl_policy` |
| 消息正文 | `thread_messages` | `id, thread_id, seq, message_id, role, message_json, created_at`（`UNIQUE(thread_id, seq)`） |
| 轨迹事件 | `trajectory_events` | `id, event_id, agent_id, thread_id, seq, ts, kind, turn_id, is_error, summary, payload_json` |
| 审批单 | `approvals` | `id, pending_id, agent_id, thread_id, session_key, user_id, channel_type, action_requests_json, review_configs_json, ask_question_index, ask_answers_json, status, created_at, decided_at, decided_by, expires_at` |
| 模型服务商 | `providers` | `id, name, kind, base_url, api_key, extra_json, models_json, enabled` |
| 连接器 | `connectors` | `id, instance_id, user_id, kind, display_name, status, shared, mcp_server_name, credential_blob, credential_expires_at, config_json` |
| 通道 | `channels` | `id, channel_id, agent_id, user_id, kind, name, config_json, enabled, runtime_lease_owner, runtime_lease_token, runtime_lease_until, runtime_generation` |
| 定时任务 | `cron_jobs` | `id, cron_id, agent_id, user_id, name, trigger, prompt, session_key, fresh_thread, model, task_type, mcp_servers, enabled, last_run_at, last_status, last_error, run_lease_owner, run_lease_token, run_lease_until` |
| 知识库 | `knowledge_bases` | `id, knowledge_base_id, owner_user_id, name, description, default_open, shared, embedding_model, embedding_dim, doc_count` |
| 知识库文档 | `knowledge_documents` | `id, document_id, kb_id, path, filename, is_dir, content_type, byte_size, content_hash, status, error_message, chunk_count` |
| 技能包元数据 | `skill_packages` | `id, skill_package_id, name, description, skill_count, icon_name, icon_url` |
| 用量 | `usage_log` | `id, ts, agent_id, user_id, thread_id, model, input_tokens, output_tokens, total_tokens, source, cache_read_tokens, reasoning_tokens, model_calls` |
| 审计 | `audit_log` | `id, ts, actor, action, target, payload` |
| 敏感值 | `secrets` | `k`(PK), `v`(BLOB), `created_at`, `rotated_at`（JWT 密钥 `k='jwt'`） |
| 运行配置 | `settings` | `key`(PK), `value`（安全策略 `key='security_policy'`） |

> **长期记忆不在控制面**：长期记忆存 Layer 3 独立记忆库（SQLite `{workspace}/memory.sqlite`；PG 下同 DSN + `schema agent_<id>`），控制面**不建** `memories` 表〔技术方案 §3.1 / §6.3；PRD FR-05〕。见 §7.1。
> **技能不是数据库表**：技能正文在文件系统 `~/.waimaoban/skills/<slug>/SKILL.md`，控制面只存 `skill_packages` 元数据〔技术方案 §6.3〕。

### 1.6 权限与可见性规则

| 规则 | 行为 |
|---|---|
| 归属隔离 | 用户维度的资源一律用 `ScopedRepo` 包装器（构造期绑定 owner，自动加条件）〔PRD D10；技术方案 §6.4〕 |
| 共享只读 | `is_shared` / `shared` 标记的资源对其他用户**只读**（FR-17） |
| 用户组授权 | `user_group` / `user_group_member` / `resource_group_grant` 三表授权；可见性统一走 `expert_visible_to(user)` 助手〔PRD FR-17〕 |
| 管理员短路 | admin 可见全部资源（除定时任务，见下） |
| 定时任务例外 | **定时任务列表仅 owner 可见，管理员也返回空**〔§2 `docs/api.md:287`；PRD FR-17〕 |
| `as_user` 代理 | 仅管理员可用，代理动作**全量写审计**〔§2 `api/common/agent.py:57`〕 |

---

## 2. 认证与用户

### 2.1 登录

**`POST /api/auth/login`**

请求：

```json
{
  "username": "michael",
  "password": "Waimaoban2026",
  "profile": "trade"
}
```

> **`profile`（工作台）字段**：取值 `trade`（外贸工作台）/ `kuajing`（跨境电商工作台）。**必填**——登录页必须先选工作台再提交凭证〔PRD FR-19〕。
> 服务端行为：校验通过后把 `profile` 写入 `users.preferences_json.profile`（记住本次选择），响应中返回该工作台信息。
> 若用户已有偏好而本次未传（兼容 API 直调场景），沿用已保存的偏好；两者都没有时返回 `PROFILE_REQUIRED`（400），**不静默选择默认值**。

响应（200）：

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "Bearer",
  "expires_in": 86400,
  "profile": {
    "id": "trade",
    "name": "外贸工作台",
    "description": "单证审核、跟单跟进、商务邮件与报价助手",
    "icon": "ship",
    "installed": true,
    "capabilities": ["doc_check", "quotation", "fx_monitor", "trade_kb"]
  },
  "user": {
    "id": "u-8f2a1c",
    "username": "michael",
    "display_name": "张子乐",
    "role": "admin",
    "locale": "zh-CN",
    "disabled": false,
    "profile": "trade"
  }
}
```

| 情况 | HTTP | code | message |
|---|---|---|---|
| 用户名或密码错误 | 401 | `LOGIN_FAILED` | 用户名或密码不正确 |
| 连续失败 5 次，锁定 900 秒 | **429** | `LOGIN_LOCKED` | 登录失败次数过多，账号已临时锁定，请稍后再试 |
| 账号被停用 | 403 | `USER_DISABLED` | 该账号已被停用，请联系管理员 |
| 未提供工作台且无历史偏好 | 400 | `PROFILE_REQUIRED` | 请先选择工作台 |
| 工作台取值非法 | 400 | `PROFILE_INVALID` | 工作台不存在，请重新选择 |
| 工作台对应行业包未安装 | 400 | `PROFILE_NOT_INSTALLED` | 该工作台的行业能力包尚未安装，请先安装后使用 |

> **登录锁定**：最大尝试 **5** 次、锁定 **900** 秒、状态码 **429**〔§3 `login_max_attempts(5)` / `login_locked_until(900s)` / `infra/errors.py:200`〕。⚠️ Octop 文档写 423、实现是 429（坑 #20），**外贸伴统一取 429**，文档与实现同源〔技术方案 §9.3〕。锁定期间继续尝试返回 429，不计入新的失败计数。

#### 密码策略

创建用户、重置密码、修改密码均走同一策略〔§3 `validate_password_policy`；技术方案 §9.1〕：

| 规则 | 违反时 code | HTTP |
|---|---|---|
| 长度 ≥ 8 位 | `PASSWORD_POLICY_VIOLATION` | 422 |
| 必须同时含字母与数字 | `PASSWORD_POLICY_VIOLATION` | 422 |
| 不得命中 14 条常见口令 denylist | `PASSWORD_POLICY_VIOLATION` | 422 |
| 不得等于旧密码 | `PASSWORD_POLICY_VIOLATION` | 422 |

denylist 为**单一来源**，CLI 与 API 共用〔技术方案 §9.1；规避坑 #11〕。

### 2.2 登出

**`POST /api/auth/logout`**

请求体：`{"refresh": true}`（可选，是否同时使 refresh token 失效）。

响应（200）：`{"logged_out": true}`

> 本地化部署下服务端无会话存储，登出的语义是**主动作废当前 token 的版本号**（递增 `password_version` 或写入 token 吊销记录），使该 token 立即失效〔技术方案 §9.2 的版本失效机制〕。

### 2.3 当前用户

**`GET /api/auth/me`**

响应（200）：

```json
{
  "id": "u-8f2a1c",
  "username": "michael",
  "display_name": "张子乐",
  "role": "admin",
  "email": "michael@example.com",
  "locale": "zh-CN",
  "disabled": false,
  "permissions": ["admin_users", "security_tool_guard", "backup_create"],
  "profile": "trade",
  "last_login_at": "2026-11-25T09:12:33+08:00"
}
```

> `profile` 字段为当前用户的**工作台偏好**〔PRD FR-19〕。

### 2.5 工作台（行业包）

**`GET /api/profiles`**

无需鉴权（登录页也要能读到可选工作台），返回可选工作台清单。

响应（200）：

```json
{
  "items": [
    {
      "id": "trade",
      "name": "外贸工作台",
      "description": "单证审核、跟单跟进、商务邮件与报价助手",
      "icon": "ship",
      "color": "#1f6feb",
      "installed": true,
      "capabilities": [
        { "key": "doc_check", "label": "单证审核" },
        { "key": "quotation", "label": "报价助手" },
        { "key": "fx_monitor", "label": "汇率监控" },
        { "key": "trade_kb", "label": "贸易知识库" }
      ],
      "default_personas": ["单证审核员", "跟单员", "商务邮件秘书"],
      "default_skill_packages": ["trade-basics"]
    },
    {
      "id": "kuajing",
      "name": "跨境电商工作台",
      "description": "选品验证、广告参谋、Listing 优化与爆款雷达",
      "icon": "rocket",
      "color": "#f0883e",
      "installed": true,
      "capabilities": [
        { "key": "ad_analyst", "label": "广告参谋" },
        { "key": "product_research", "label": "选品验证" },
        { "key": "listing_optimizer", "label": "Listing 优化" },
        { "key": "hot_radar", "label": "爆款雷达" }
      ],
      "default_personas": ["广告参谋", "选品验证师", "Listing 优化师"],
      "default_skill_packages": ["kuajing-basics"]
    }
  ]
}
```

> `installed=false` 表示该工作台对应的行业能力包尚未安装（P12 / P13 阶段产出）——登录页仍展示该卡片但置灰，点击时提示"该工作台的行业能力包尚未安装"，**不阻断登录**。

**`PUT /api/auth/profile`**

切换当前用户的工作台（控制台右上角切换器调用）。

请求：

```json
{ "profile": "kuajing", "remember": true }
```

响应（200）：

```json
{ "profile": "kuajing", "name": "跨境电商工作台", "remember": true }
```

| 情况 | HTTP | code | message |
|---|---|---|---|
| 工作台取值非法 | 400 | `PROFILE_INVALID` | 工作台不存在，请重新选择 |
| 行业包未安装 | 400 | `PROFILE_NOT_INSTALLED` | 该工作台的行业能力包尚未安装，请先安装后使用 |

> `remember=true` 时写入 `users.preferences_json.profile`（下次登录默认回填）；`false` 时仅本次会话生效，不改偏好。
> **切换不删除、不迁移、不隐藏任何已有资源**〔PRD FR-19〕——专家、技能、知识库、会话在同一账号下始终可见。

**`PUT /api/admin/users/{id}/profile`**（管理员）

为指定用户设置默认工作台。

请求：`{"profile": "trade"}`
响应（200）：`{"user_id": "u-8f2a1c", "profile": "trade"}`

| 情况 | HTTP | code | message |
|---|---|---|---|
| 用户不存在 | 404 | `USER_NOT_FOUND` | 用户不存在 |
| 工作台取值非法 | 400 | `PROFILE_INVALID` | 工作台不存在，请重新选择 |

### 2.6 刷新令牌

**`POST /api/auth/refresh`**

请求：`{"refresh_token": "<refresh_token>"}`（无 refresh_token 时可传当前 access_token，服务端按 purpose 判定）。

响应（200）：

```json
{
  "access_token": "<新 access_token>",
  "token_type": "Bearer",
  "expires_in": 86400
}
```

| 情况 | HTTP | code |
|---|---|---|
| token 过期 / 无效 | 401 | `TOKEN_EXPIRED` / `TOKEN_INVALID` |
| `purpose` 不符 | 401 | `TOKEN_PURPOSE_INVALID` |
| 版本号与库不一致（改过密码） | 401 | `TOKEN_VERSION_MISMATCH` |

### 2.5 滑动续期（响应头）

**除显式调用 `/api/auth/refresh` 外，任何已鉴权请求都可能返回续期头。**

| 响应头 | 含义 |
|---|---|
| `X-Waimaoban-Access-Token` | 新的 access token |

- **触发条件**：当前 token 剩余寿命 < **2/3 TTL**（默认 TTL 86400 秒 = 24 小时）〔§3 `api/deps.py:35,160`；技术方案 §9.2〕。
- **命名**：`X-Waimaoban-Access-Token`（Octop 为 `X-Octop-Access-Token`；改名属破坏性变更，见 CONTRACT §7）〔技术方案 §9.2〕。
- **客户端行为**：收到非空该头即替换本地 access token；该头缺失或为空表示无需续期。
- 首次启动时 JWT 密钥由 `os.urandom(32)` 生成并写入 DB `secrets` 表 `k='jwt'`〔§3 `infra/server.py:856`〕；密钥轮换（`waimaoban admin rotate-secret jwt`）后**全部旧 token 立即失效**。

### 2.6 JWT 载荷与校验

| 项 | 约定 |
|---|---|
| 算法 | HS256 |
| `purpose` | **必填**：`access` / `mfa` / `reauth`；**缺失即拒绝**（fail-closed，不降级）〔§3 `infra/auth/tokens.py:11-17,44`；CONTRACT F-07〕 |
| 版本字段 | `password_version` / `mfa_version`，必须等于 DB 当前值 → **改密码即全量失效**〔§3 `api/deps.py:141-156`；CONTRACT F-08〕 |
| 默认 TTL | 86400 秒 |
| 密钥位置 | DB `secrets` 表 `k='jwt'`（**不在文件里**）〔§3 `api/deps.py:116`；规避坑 #1〕 |

### 2.7 用户管理（管理员）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/users` | 用户列表（分页；过滤 `role`、`q`、`disabled`） |
| POST | `/api/users` | 创建用户 `{username, password, display_name?, role, email?}` → 201 |
| GET | `/api/users/{user_id}` | 用户详情 |
| PATCH | `/api/users/{user_id}` | 改角色 / 改名 / 改邮箱 / 启停 `{role?, display_name?, email?, disabled?}` |
| DELETE | `/api/users/{user_id}` | 删除用户（`{"confirm": true}` 二次确认） |
| POST | `/api/users/{user_id}/password/reset` | 管理员重置密码 `{password}` → 强制 `password_version` 自增，旧 token 全部失效 |
| POST | `/api/users/{user_id}/password/change` | 用户自助改密 `{old_password, new_password}` |

| 情况 | HTTP | code |
|---|---|---|
| 用户名已存在 | 409 | `USERNAME_TAKEN` |
| 目标用户不存在 | 404 | `USER_NOT_FOUND` |
| 普通用户调用管理端点 | 403 | `FORBIDDEN` |
| 密码不合策略 | 422 | `PASSWORD_POLICY_VIOLATION` |

> **删除用户的语义**：删除账号后，其**私有专家 / 会话 / 记忆**随之失效（用户维度资源按 `ScopedRepo` 隔离），但**工作区目录与长期记忆库在专家软删后保留 30 天**再清理〔CONTRACT §3.2〕。客户资料仍留在本机数据库，符合 PRD US-07。

### 2.8 身份代理（as_user，仅管理员）

**`POST /api/auth/as-user`**

请求：

```json
{
  "username": "lifang",
  "reason": "协助业务员排查报价审批不通过的问题"
}
```

响应（200）：

```json
{
  "access_token": "<代理 token>",
  "token_type": "Bearer",
  "expires_in": 900,
  "effective_user": { "id": "u-3b77d2", "username": "lifang", "role": "user" }
}
```

| 项 | 约定 |
|---|---|
| 权限 | **仅管理员**；普通用户调用 → 403 `AS_USER_FORBIDDEN` |
| 有效期 | 900 秒（短时令牌） |
| 审计 | 代理动作**全量写审计**：`audit_log.action = 'auth.as_user'`，`target` 记录被代理用户 id，`payload` 记录 `reason`〔PRD FR-06 / FR-17〕 |
| 越权 | 代理后仍按被代理用户的可见性集合访问，**不放大权限**〔PRD D10〕 |

### 2.9 用户组与资源授权

| 方法 | 路径 | 说明 |
|---|---|---|
| GET/POST | `/api/user-groups` | 用户组列表 / 创建 `{name, description?}` |
| GET/PATCH/DELETE | `/api/user-groups/{group_id}` | 详情 / 更新 / 删除 |
| GET/POST | `/api/user-groups/{group_id}/members` | 成员列表 / 添加 `{user_id}` |
| DELETE | `/api/user-groups/{group_id}/members/{user_id}` | 移除成员 |
| GET/POST | `/api/resource-group-grants` | 授权列表 / 授权 `{resource_type, resource_id, group_id, permission}` |
| DELETE | `/api/resource-group-grants/{grant_id}` | 取消授权 |

`resource_type` 取值：`agent` / `knowledge_base` / `connector`；`permission` 取值：`read` / `write`（共享资源一律只读）〔PRD FR-17〕。

---

## 3. 专家（agents）

> 专家聚合根 = 人设 + 模型绑定 + 独立工作区 + 记忆 + 通道 + cron + 知识库绑定 + MCP 绑定〔PRD FR-03〕。
> 对应表：`agents`。对外主键使用 **`agent_id`**（可读、可复现），与 `agents.agent_id` 列一致〔技术方案 §6.1〕。

### 3.1 专家 CRUD

| 方法 | 路径 | 说明 | 权限 |
|---|---|---|---|
| GET | `/api/agents` | 我的专家列表（分页；过滤 `kind`、`enabled`、`q`、`shared`） | 本人 + 共享 + 用户组授权 |
| POST | `/api/agents` | 创建专家 | 本人 |
| GET | `/api/agents/{agent_id}` | 详情 | 可见即可 |
| PATCH | `/api/agents/{agent_id}` | 更新 | 属主 / 管理员 |
| DELETE | `/api/agents/{agent_id}` | **软删**（`{"confirm": true}`） | 属主 / 管理员 |
| POST | `/api/agents/{agent_id}/enable` | 启用 | 属主 / 管理员 |
| POST | `/api/agents/{agent_id}/disable` | 停用 | 属主 / 管理员 |

**创建请求**：

```json
{
  "name": "单证审核专家",
  "description": "核对信用证、商业发票、装箱单、提单之间的字段一致性",
  "template_name": "doc_checker",
  "persona_mbti": "ISTJ",
  "default_model": "deepseek-chat",
  "system_prompt": "你是资深外贸单证审核员……",
  "kind": "expert",
  "icon": "📄",
  "color": "#2F54EB",
  "skill_package_ids": ["sp-doc-check"],
  "knowledge_base_ids": ["kb-trade-basics"],
  "mcp_servers": ["mcp-erp"],
  "welcome_message": "把信用证和发票发给我，我帮你逐项勾稽。"
}
```

**创建响应（201）**：

```json
{
  "agent_id": "a-7c31d9",
  "name": "单证审核专家",
  "description": "核对信用证、商业发票、装箱单、提单之间的字段一致性",
  "kind": "expert",
  "template_name": "doc_checker",
  "persona_mbti": "ISTJ",
  "default_model": "deepseek-chat",
  "system_prompt": "你是资深外贸单证审核员……",
  "enabled": true,
  "icon": "📄",
  "color": "#2F54EB",
  "is_shared": false,
  "published_expert_id": null,
  "skill_package_ids": ["sp-doc-check"],
  "knowledge_base_ids": ["kb-trade-basics"],
  "mcp_servers": ["mcp-erp"],
  "welcome_message": "把信用证和发票发给我，我帮你逐项勾稽。",
  "last_state": "created",
  "last_error": null,
  "workspace_path": "~/.waimaoban/agents/a-7c31d9",
  "created_at": "2026-11-25T10:02:11+08:00"
}
```

| 情况 | HTTP | code |
|---|---|---|
| 专家不存在 / 已软删 | 404 | `AGENT_NOT_FOUND` |
| 专家已停用（任何入口发消息） | 403 | `AGENT_DISABLED`（"该专家已停用"） |
| 专家未绑定模型 | 422 | `AGENT_MODEL_UNBOUND` |
| 名称重复 | 409 | `AGENT_NAME_DUPLICATED` |
| 共享只读副本被改 | 403 | `AGENT_SHARED_READONLY` |
| 停用专家仍收消息 | 403 | `AGENT_DISABLED`〔CONTRACT §3.2〕 |

> **生命周期**：`created → active → disabled → deleted`（软删）〔CONTRACT §3.2〕。软删后工作区保留 **30 天**。
> **运行时重建**：状态变更后立即 `Processor.upsert()` / `drop()`，无需重启〔CONTRACT §3.2〕。

### 3.2 共享专家（published_experts）

共享 = **只读副本**；他人使用需在自己的账号下"创建副本"。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/published-experts` | 共享专家库列表（分页；过滤 `category`、`q`） |
| GET | `/api/published-experts/{published_expert_id}` | 共享专家详情 |
| POST | `/api/agents/{agent_id}/publish` | 发布为共享专家：`{"category": "外贸单证", "description": "..."}` → 写 `agents.published_expert_id` |
| DELETE | `/api/agents/{agent_id}/publish` | 取消发布 |
| POST | `/api/published-experts/{published_expert_id}/clone` | 复制为我的专家（可改人设与模型） |

| 情况 | HTTP | code |
|---|---|---|
| 共享专家不存在 | 404 | `PUBLISHED_EXPERT_NOT_FOUND` |
| 取消发布时本专家未发布 | 409 | `AGENT_NOT_PUBLISHED` |

> **可见性**：共享专家对同实例所有用户可见；**不可直接编辑**，只能 clone〔PRD FR-03 / FR-17〕。
> **cron 例外**：共享专家 clone 出的副本归属本人，其定时任务仅本人可见。

### 3.3 人设模板与 MBTI

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/personas` | 人设模板列表：`{"items":[{"name":"doc_checker","label":"单证审核员","emoji":"📄","summary":"……","content":"# SOUL.md …"}]}` |
| GET | `/api/personas/{name}` | 单个模板正文（`SOUL.md` 原文） |
| GET | `/api/personas/mbti` | MBTI 16 型列表：`{"items":[{"code":"ISTJ","label":"物流师","traits":"……"}]}` |

> 内置人设模板 ≥ 6 个（通用助手 / 单证审核员 / 跟单员 / 商务邮件秘书 / 市场分析师 / 程序员）〔PRD FR-03〕。
> 人设渲染走 `PersonaLoader.render()` + 可选 MBTI 变换〔§1 `infra/persona/loader.py:56`；`:3068`〕。
> `persona_mbti` 为**可选**参数；不传则按模板原文渲染。

### 3.4 模型绑定

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/agents/{agent_id}/model` | 当前绑定：`{"default_model":"deepseek-chat","model_ref":"…","kind":"openai_compatible"}` |
| PUT | `/api/agents/{agent_id}/model` | 绑定模型 `{"default_model":"deepseek-chat"}` |
| DELETE | `/api/agents/{agent_id}/model` | 解绑 |
| GET | `/api/agents/{agent_id}/models/available` | 可选模型列表（来自 `providers.models_json` + `enabled`） |

> 绑定/解绑后立即生效（触发 `Processor.upsert()` 热重载），**无需重启**〔CONTRACT §3.2〕。
> 未绑定模型时任何对话请求 → 422 `AGENT_MODEL_UNBOUND`（"该专家尚未绑定模型"）。

### 3.5 工作区

工作区 = `~/.waimaoban/agents/<agent_id>/`，是 root 的子目录；与 root（权限边界）**严格分离**〔技术方案 §10.1〕。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/agents/{agent_id}/workspace` | 列出工作区文件（`?path=` 子目录，`recursive`） |
| GET | `/api/agents/{agent_id}/workspace/file` | 读取文件（`?path=`），返回 `{"path","mime","content_base64"}` |
| PUT | `/api/agents/{agent_id}/workspace/file` | 写入文件 `{"path","content_base64"}` |
| DELETE | `/api/agents/{agent_id}/workspace/file` | 删除文件（`?path=`） |
| GET | `/api/agents/{agent_id}/workspace/system-files` | 人格文件清单（`SOUL.md / IDENTITY.md / USER.md / MEMORY.md / AGENTS.md`）〔§1 `workspace/dir.py:498`〕 |
| GET | `/api/agents/{agent_id}/workspace/system-files/{name}` | 读取人格文件原文（如 `SOUL.md`） |
| PUT | `/api/agents/{agent_id}/workspace/system-files/{name}` | 写入人格文件 |
| GET | `/api/agents/{agent_id}/workspace/usage` | 工作区占用：`{"bytes":123456,"file_count":87}` |

| 情况 | HTTP | code |
|---|---|---|
| 路径越界（逃出 root / 命中 denylist / 符号链接外跳） | 403 | `PATH_ESCAPE_BLOCKED`（"文件路径超出允许范围，已拒绝"）〔F-06〕 |
| 文件不存在 | 404 | `FILE_NOT_FOUND` |
| 文件过大 | 413 | `PAYLOAD_TOO_LARGE` |

> **路径防护**：一律 `os.path.realpath` + 包含判定；**不提供**"允许任意绝对路径"的开关〔技术方案 §10.3；规避坑 #6〕。
> **Windows 跨盘**：root 与 workspace 不同盘时启动即被拒（500 `CROSS_DISK_CONFIG`），写配置时也会拒绝〔F-19〕。

### 3.6 外贸与跨境垂直能力端点

> 对应 PRD **FR-15**（外贸垂直能力包）与跨境行业包 **FR-K01~FR-K06**〔`docs/business-kuajing/行业包能力规格-爆款全链路.md`〕。
> 这些端点是外贸伴相对通用助手的**差异化能力**，与内置技能（`skills/trade/`、`skills/kuajing/`）配套使用。

#### 3.6.1 单证审核（FR-15）

**`POST /api/trade/doc-check`** —— 提交单证勾稽比对。

请求（JSON 或 multipart 二选一）：

```json
{
  "documents": [
    { "kind": "lc",       "name": "信用证.pdf",        "text": "…" },
    { "kind": "invoice",  "name": "商业发票.pdf",      "text": "…" },
    { "kind": "packing",  "name": "装箱单.pdf",        "text": "…" },
    { "kind": "bl",       "name": "提单.pdf",          "text": "…" }
  ],
  "agent_id": "a-7c31d9"
}
```

`kind` 取值：`lc`（信用证）/ `invoice`（商业发票）/ `packing`（装箱单）/ `bl`（提单）/ `origin`（产地证）/ `insurance`（保险单）〔PRD FR-15；`src/waimaoban/api/trade.py`〕。

multipart 形式：`file` 字段可重复上传，文件名需带单证类型前缀（如 `invoice-测试.pdf`），否则 422 `TRADE_DOC_KIND_MISSING`。

响应（200）：

```json
{
  "check_id": "chk-2f81a0",
  "agent_id": "a-7c31d9",
  "created_at": "2026-11-25T10:11:02+08:00",
  "summary": {
    "document_count": 4,
    "issue_count": 3,
    "risk_level": "high",
    "text": "共发现 3 处差异，其中 1 处金额不符，请优先核对信用证金额与商业发票金额。"
  },
  "findings": [
    {
      "code": "AMOUNT_MISMATCH",
      "severity": "high",
      "category": "金额勾稽",
      "title": "信用证金额与商业发票金额不一致",
      "detail": "信用证金额 128,500.00 USD，商业发票金额 128,000.00 USD，差额 500.00 USD。",
      "documents": ["信用证.pdf", "商业发票.pdf"],
      "expected": "128,500.00 USD",
      "actual": "128,000.00 USD",
      "suggestion": "请核对并统一发票金额，或准备改证申请。"
    },
    {
      "code": "DATE_SEQUENCE_VIOLATION",
      "severity": "medium",
      "category": "日期逻辑",
      "title": "提单日期早于发票日期",
      "detail": "提单日期 2026-10-02，商业发票日期 2026-10-08。",
      "documents": ["提单.pdf", "商业发票.pdf"],
      "suggestion": "按 UCP600 要求核对单据日期先后顺序。"
    }
  ],
  "disclaimer": "本结果由 AI 辅助生成，供人工复核使用，不构成法律意见。"
}
```

| 情况 | HTTP | code |
|---|---|---|
| 未提供单证 | 422 | `TRADE_DOCS_REQUIRED` |
| 单证类型无法识别 | 422 | `TRADE_DOC_KIND_MISSING` |
| 文档超限（> 50 MB） | 413 | `PAYLOAD_TOO_LARGE` |
| 专家不存在 / 无权 | 404 / 403 | `AGENT_NOT_FOUND` / `FORBIDDEN` |

**`GET /api/trade/doc-check/{check_id}`** —— 查询审核结果（同一份结果可反复查询，便于留档与审计）。

响应体同上；若 `check_id` 不存在 → 404 `TRADE_CHECK_NOT_FOUND`。

> 单证审核的**差异清单是结构化输出**（金额、毛净重、日期倒签、溢短装条款），满足 PRD FR-15 的验收要求；每次提交写审计（`audit_log.action='trade.doc_check'`）。

#### 3.6.2 报价助手（FR-15）

**`POST /api/trade/quote`** —— 报价底线核对。越线即转人工审批（走 HITL，§6）。

请求：

```json
{
  "agent_id": "a-7c31d9",
  "price": 12.5,
  "floor": 12.8,
  "texts": ["FOB 上海，最低可谈 12.8 美元", "数量 5000 件"]
}
```

| 情况 | 响应 |
|---|---|
| 未越线（200） | `{"allowed": true, "price": 12.5, "floor": 12.8, "over": false, "margin": 0.3, "warning": null, "disclaimer": "…"}` |
| 越线（200，转审批） | `{"allowed": false, "price": 12.5, "floor": 12.8, "over": true, "warning": "已越线，需人工确认", "approval_id": "<pending_id UUID>", "disclaimer": "…"}` |
| 未提供底线且资料中无法提取 | 422 `QUOTE_FLOOR_MISSING`（"没有找到报价底线，请在资料中写明「报价底线：数字」"） |

> `floor` 缺省时从 `texts` 中按"报价底线：<数字>"模式提取〔`src/waimaoban/trade` `find_floor`〕。
> 越线时服务端**同步创建审批单**（落库 `approvals`），返回 `approval_id` 即 `pending_id`（UUID4）。

#### 3.6.3 汇率监控（FR-15）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/trade/fx` | 汇率中间价看板：`{"base":"USD","rates":[{"pair":"USD/CNY","rate":7.1234,"updated_at":"…"}],"text":"美元/人民币 7.1234 …"}` |
| POST | `/api/trade/fx/notify` | 立即推送一次中间价到通道：`{"agent_id":"a-7c31d9"}` → `{"delivered": true, "text": "…"}` |
| GET | `/api/trade/fx/monitors` | 监控配置列表（分页） |
| POST | `/api/trade/fx/monitors` | 新建监控配置：`{"agent_id":"a-7c31d9","pairs":["USD/CNY","EUR/CNY"],"threshold_pct":0.5,"channel_id":"ch-3a2f","cron_id":"cj-88b1","enabled":true}` |
| PATCH | `/api/trade/fx/monitors/{monitor_id}` | 更新配置 |
| DELETE | `/api/trade/fx/monitors/{monitor_id}` | 删除配置 |
| POST | `/api/trade/fx/monitors/{monitor_id}/trigger` | 立即跑一次监控 |

| 情况 | HTTP | code |
|---|---|---|
| 通道未接入 | 200 | 返回 `{"delivered": false, "notice": "即时通讯通道未接入，结果已写入任务通知"}`（**不报错**） |
| 监控项不存在 | 404 | `FX_MONITOR_NOT_FOUND` |
| 币对格式非法 | 422 | `FX_PAIR_INVALID` |

> 汇率监控的**每日推送**由定时任务驱动（§10），因此 `cron_id` 与 `channel_id` 是关联字段；未配置通道时降级为写入 `notifications` 表〔PRD FR-15 / FR-12〕。

#### 3.6.4 贸易知识库命中查询（FR-15）

贸易知识库预置 Incoterms、UCP600、单证审核要点，随安装包内置〔PRD FR-15〕。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/trade/knowledge/search` | 在贸易知识库内检索：`?query=UCP600 交单期&k=8` → 命中块与分数（结构同 §8.3 检索响应） |
| GET | `/api/trade/knowledge/hits` | 命中查询（按文档维度聚合）：`?query=…` → `{"items":[{"doc":"UCP600.pdf","chunk":12,"quote":"…","score":0.83}]}` |
| GET | `/api/trade/hs` | HS 编码速查：`?query= 涤纶衬衫` → `{"items":[{"code":"6205.30","name":"男式衬衫","desc":"…"}],"message":""}` |
| GET | `/api/trade/incoterms` | 贸易术语速查：`?term=FOB` → `{"code":"FOB","name":"装运港船上交货","obligations":{"seller":"…","buyer":"…"},"risk_transfer":"…"}` |

| 情况 | HTTP | code |
|---|---|---|
| 离线编码表无此记录 | 200 | `{"items":[], "message":"离线编码表里没有这条记录"}` |
| 查询为空 | 422 | `QUERY_REQUIRED` |

> **不得编造**：HS 编码表与 Incoterms 均为**离线内置表**，查不到就明说"没有这条记录"，不得由模型编造编码号〔PRD FR-15；NFR-K3 同理〕。

#### 3.6.5 爆款雷达与预测（跨境包 FR-K04 / FR-K06）

> 跨境伴产品线能力，落本地 SQLite + FTS5，历史可回溯〔FR-K04〕。

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/kuajing/radar/cards` | 建跟踪卡：`{"keyword":"portable blender","category":"厨房小电"}` → `{"card_id":"rc-5d21","keyword":"portable blender","category":"厨房小电","created_at":"…"}` |
| GET | `/api/kuajing/radar/cards` | 跟踪卡列表（分页；过滤 `keyword`、`category`） |
| GET | `/api/kuajing/radar/cards/{card_id}` | 跟踪卡详情（含历史曲线 `history`） |
| POST | `/api/kuajing/radar/cards/{card_id}/import` | 导入 CSV 手工数据（数据源降级兜底路径）：`{"csv":"日期,搜索量,社媒讨论,评论量,价格带\n…"}` |
| GET | `/api/kuajing/radar/cards/{card_id}/report` | 四维周报（搜索量增量 / 社媒讨论增速 / 评论增速 / 价格带分布） |
| POST | `/api/kuajing/radar/cards/{card_id}/alerts` | 手动触发异常波动检查（周环比 > 50% 告警推送） |
| POST | `/api/kuajing/predictions` | 爆款预测评分：`{"card_id":"rc-5d21","expert_id":"a-7c31d9"}` |
| GET | `/api/kuajing/predictions/{prediction_id}` | 查询预测评分与因子明细 |
| POST | `/api/kuajing/plans` | 生成提前作战方案包：`{"expert_id":"a-7c31d9","keyword":"portable blender","values":{"score":82}}` |

**预测响应**：

```json
{
  "prediction_id": "pd-77a0c2",
  "card_id": "rc-5d21",
  "score": 82,
  "threshold": 70,
  "factors": [
    { "name": "搜索量增速", "weight": 0.35, "value": 1.42, "contribution": 0.34 },
    { "name": "社媒讨论增速", "weight": 0.25, "value": 0.88, "contribution": 0.19 },
    { "name": "新品流入速度", "weight": 0.20, "value": 1.10, "contribution": 0.17 },
    { "name": "季节性因子", "weight": 0.20, "value": 0.60, "contribution": 0.12 }
  ],
  "missing_dimensions": [],
  "plan": {
    "product": { "title": "…", "specs": [], "target_cost": 8.4, "price_band": [19.9, 24.9] },
    "listing": { "title": "…", "bullets": [], "a_plus": "…" },
    "scripts": [{ "platform": "TikTok", "hook": "…", "shots": [], "voiceover": "…" }],
    "ads": { "budget_tiers": [], "kol_talking_points": [] }
  },
  "reminders": [
    { "name": "备货提醒", "expr": "cron:0 9 15 11 *", "prompt": "确认备货进度" },
    { "name": "上架提醒", "expr": "cron:0 9 22 11 *", "prompt": "确认上架素材" }
  ],
  "disclaimer": "AI 预测仅供参考，不构成投资/备货建议；重大备货决策请人工确认。"
}
```

| 情况 | HTTP | code |
|---|---|---|
| 跟踪卡不存在 | 404 | `RADAR_CARD_NOT_FOUND` |
| 数据源不可用 / 维度缺失 | 200 | 报告内 `"missing_dimensions":["评论增速"]`，**明确标注缺失，禁止编造**〔NFR-K3〕 |
| 评分低于阈值 | 200 | `{"score": 61, "threshold": 70, "plan": null, "disclaimer": "…"}`（不生成方案包） |

> 生成的方案包会**联动创建定时任务**（备货→发货→上架→投放甘特提醒），复用 §10 的 cron 能力〔FR-K06〕。

#### 3.6.6 合规跟款与内容落地（FR-K05 / FR-K02 / FR-K01 / FR-K03）

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/kuajing/follow` | 爆款拆解 + 差异化方案：`{"text":"…爆款详情…","price":19.9,"reviews":["…"]}` |
| POST | `/api/kuajing/scripts` | 短视频脚本：`{"topic":"…","platform":"TikTok","expert_id":"a-7c31d9"}` |
| POST | `/api/kuajing/media` | 视频生成（可插拔 Provider，本地只做编排）：`{"topic":"…","platform":"TikTok","expert_id":"…"}` |
| GET | `/api/kuajing/usage` | 视频生成用量与计费透传统计 |
| POST | `/api/kuajing/comments` | 评论情感归类 + 回复草稿：`{"comments":["…"]}` → `{"drafts":[…],"sent":false}` |
| POST | `/api/kuajing/drafts` | 独立站 SEO 文章草稿：`{"keyword":"…","count":3}` |
| POST | `/api/kuajing/inspect` | 站点巡检：`{"url":"https://…","expert_id":"…"}` |

**跟款响应**：

```json
{
  "refused": false,
  "breakdown": {
    "selling_points": ["便携", "USB-C 快充"],
    "price_band": [19.9, 24.9],
    "gross_margin": 0.58,
    "pain_points_top10": [{ "text": "…", "count": 42 }],
    "supply_chain": ["深圳小批量代工"],
    "traffic_structure": { "organic": 0.6, "ads": 0.25, "kol": 0.15 }
  },
  "differentiation": [
    { "direction": "功能微创新", "target_audience": "…", "price": 22.9, "validation": "…", "ip_risk": "low" }
  ],
  "ip_check": {
    "risk_level": "medium",
    "items": [
      { "type": "商标", "note": "目标品牌商标不可直接使用，建议改为自有品牌" },
      { "type": "外观专利", "note": "外观相似度较高，量产前请自查或咨询律师" }
    ],
    "disclaimer": "以上为风险提示，非法律意见。"
  }
}
```

| 情况 | HTTP | code |
|---|---|---|
| 请求仿冒品牌（复制商标字样 / logo / patented 设计） | 200 | `{"refused": true, "message": "该请求涉及明确的商标/专利侵权风险，已拒绝。请改为自有品牌改造方向。", "alternatives":[…]}`〔NFR-K1 fail-closed〕 |
| 目标关键词命中红线 | 422 | `KUAJING_REFUSED` |
| 视频 Provider 未配置 Key | 400 | `VIDEO_PROVIDER_NOT_CONFIGURED`（**中文引导，不崩溃**）〔AC-K4〕 |
| 站点巡检异常 | 200 | `{"reachable":true,"ssl_days":9,"broken":3,"alerts":["SSL 证书 9 天后到期","3 条断链"]}` |

> **合规红线不可覆盖**：FR-K05 / FR-K02 的拒绝规则写入系统 prompt 底层，**用户自定义专家也无法解除**〔NFR-K1；技术方案 §11.1 默认 block 原则〕。
> **评论区不自动回复**：IM 通道不自动回复粉丝，回复草稿须人工确认后再发〔FR-K01〕。

---

## 4. 模型与供应商（providers）

> 对应表 `providers`。凭据（`api_key`）**Fernet 加密后入库**，密钥本体存 DB `secrets` 表 `k='provider'`〔技术方案 §9.5；PRD FR-18〕。
> **API Key 永不回显**：读接口只返回 `has_api_key` 与掩码。

### 4.1 登记与 CRUD

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/providers` | 服务商列表（分页；过滤 `kind`、`enabled`、`q`） |
| POST | `/api/providers` | 登记 |
| GET | `/api/providers/{provider_id}` | 详情（**不含明文 Key**） |
| PATCH | `/api/providers/{provider_id}` | 更新（改 `base_url`、`models_json`、`enabled`；改 Key 需走 `PUT /api/providers/{id}/credential`） |
| PUT | `/api/providers/{provider_id}/credential` | 录入/轮换 API Key `{"api_key":"sk-…"}` |
| DELETE | `/api/providers/{provider_id}/credential` | 清除 API Key |
| DELETE | `/api/providers/{provider_id}` | 删除服务商（有专家绑定时 409 `PROVIDER_IN_USE`） |

**登记请求**：

```json
{
  "name": "deepseek",
  "kind": "openai_compatible",
  "base_url": "https://api.deepseek.com/v1",
  "api_key": "sk-xxxxxxxx",
  "models": ["deepseek-chat", "deepseek-reasoner"],
  "extra": { "timeout_seconds": 60 }
}
```

`kind` 取值：`openai_compatible`（DeepSeek / GLM / Kimi / 通义等）/ `ollama`（本地）〔PRD FR-02；技术方案 §1〕。

**登记响应（201）**：

```json
{
  "provider_id": "p-9ab3e1",
  "name": "deepseek",
  "kind": "openai_compatible",
  "base_url": "https://api.deepseek.com/v1",
  "has_api_key": true,
  "api_key_masked": "sk-****ef12",
  "models": ["deepseek-chat", "deepseek-reasoner"],
  "extra": { "timeout_seconds": 60 },
  "enabled": true,
  "created_at": "2026-11-25T09:40:12+08:00"
}
```

| 情况 | HTTP | code |
|---|---|---|
| 名称重复 | 409 | `PROVIDER_NAME_DUPLICATED` |
| 服务商不存在 | 404 | `PROVIDER_NOT_FOUND` |
| 被专家绑定 | 409 | `PROVIDER_IN_USE` |
| 解密失败（密文被篡改） | 500 | `DECRYPT_FAILED`（"凭据无法解密，请重新授权"）〔F-15；AC-12〕 |

> ⚠️ **解密失败必须硬失败**：Fernet `InvalidToken` → 抛错 + 写审计，**绝不回退返回存储原值**，也**不保留 legacy 明文兼容**〔PRD FR-18；技术方案 §9.5；规避坑 #15〕。

### 4.2 连通性测试

**`POST /api/providers/{provider_id}/test`**

请求：`{"model":"deepseek-chat","prompt":"ping"}`（`prompt` 缺省发一条 1 token 消息）。

响应（200）：

```json
{
  "ok": true,
  "model": "deepseek-chat",
  "latency_ms": 812,
  "reply": "pong",
  "usage": { "input_tokens": 6, "output_tokens": 1, "total_tokens": 7 }
}
```

| 情况 | HTTP | code |
|---|---|---|
| API Key 无效 | 400 | `PROVIDER_KEY_INVALID`（"模型 API 密钥无效，请在 设置→模型 中检查"）〔CONTRACT §4.4〕 |
| 连通失败 / 超时 | 502 | `PROVIDER_TEST_FAILED`（"模型服务商连通性测试失败"） |
| 上游限流 | 429 | `LLM_RATE_LIMITED` |

### 4.3 用量统计

**`GET /api/providers/{provider_id}/usage`**

查询参数：`from` / `to`（ISO8601）、`group_by`（`model` / `day` / `agent_id`，默认 `day`）。

响应（200）：

```json
{
  "items": [
    { "key": "2026-11-25", "model": "deepseek-chat", "input_tokens": 182340, "output_tokens": 42150, "total_tokens": 224490, "model_calls": 312, "cache_read_tokens": 0, "reasoning_tokens": 0 }
  ],
  "total": 224490,
  "page": 1,
  "page_size": 20
}
```

**`GET /api/usage`** —— 全局用量（管理员见全部；普通用户仅自己）：查询参数 `from` / `to` / `agent_id` / `model` / `group_by`。明细落在 `usage_log` 表〔技术方案 §6.1〕。

> 云 API 费用由模型服务商计；外贸伴只做用量可见与日限额告警（PRD NFR-03 / 待确认项 7）。

---

## 5. 会话与聊天

### 5.1 通道分工（**v2 关键变更**）

| 通道 | 端点 | 用途 |
|---|---|---|
| **WebSocket（主）** | `WS /api/agents/{agent_id}/chat/ws?token=<jwt>` | 聊天主通道：流式回复、取消、引导消息〔§4 `api/routers/chat/ws.py:54`〕 |
| SSE（辅 1） | `POST /api/agents/{agent_id}/chat/hitl/resume` | HITL 审批恢复（一次性续跑）〔§6 `api/routers/chat/routes.py:227`〕 |
| SSE（辅 2） | `GET /api/agents/{agent_id}/threads/{thread_id}/trajectory/stream` | 轨迹事件流（`after_seq` / `Last-Event-ID` 续传）〔§4〕 |

> v1 的 `POST /api/sessions/{id}/chat`（SSE 全量流式）**已废弃**：聊天主链路不再走 SSE〔PRD 决策 D8；AC-08〕。

### 5.2 会话与线程

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/sessions` | 会话列表（分页；过滤 `agent_id`、`channel_type`、`q`、`pinned`） |
| POST | `/api/sessions` | 新建会话 `{"agent_id":"a-7c31d9","title":"本周询盘跟进","channel_type":"web"}` |
| GET | `/api/sessions/{session_id}` | 会话详情（含 `session_key`、`thread_id`、`unread_count`） |
| PATCH | `/api/sessions/{session_id}` | 改标题 / 置顶 |
| DELETE | `/api/sessions/{session_id}` | 删除会话 |
| GET | `/api/threads/{thread_id}` | 线程详情（`title`、`pinned`、`last_active`、`model_ref`、`conversation_mode`） |
| PATCH | `/api/threads/{thread_id}` | 改标题 / 置顶 / 固定模型 `model_ref` |
| GET | `/api/threads/{thread_id}/trajectory` | 轨迹事件分页查询（非流式） |

> **会话键** `sessions.session_key` 唯一：优先 `metadata["session_key"]`；Telegram topic 用三段式 `channel_id/chat_id/topic_id`；其余由 `ThreadRegistry.make_key(agent_id, channel_type, subject_id, chat_type)` 生成〔§5 `infra/gateway/process/message_keys.py:158`；技术方案 §16.3〕。

### 5.3 历史消息查询

**`GET /api/sessions/{session_id}/messages`**

查询参数：`page` / `page_size` / `role` / `from` / `to`。

响应（200）：

```json
{
  "items": [
    {
      "message_id": "m-31ab",
      "seq": 12,
      "role": "assistant",
      "content": "已完成信用证与商业发票的勾稽，发现 3 处差异……",
      "status": "done",
      "refs": [{ "kb_id": "kb-trade-basics", "doc": "UCP600.pdf", "chunk": 12, "quote": "……FOB Shanghai……" }],
      "tool_calls": [],
      "usage": { "input_tokens": 1204, "output_tokens": 388, "total_tokens": 1592 },
      "created_at": "2026-11-25T10:12:03+08:00"
    }
  ],
  "total": 12,
  "page": 1,
  "page_size": 20
}
```

> 消息正文存 Layer 2 checkpoint 库（`thread_messages`），`UNIQUE(thread_id, seq)`〔技术方案 §3.1〕。

### 5.4 全文搜索

**`GET /api/messages/search`**

查询参数：`q`（必填）、`agent_id`、`session_id`、`role`、`from`、`to`、`page`、`page_size`。

响应（200）：标准分页结构，`items[]` 元素为 `{message_id, thread_id, session_id, agent_id, role, snippet, created_at}`。

| 情况 | HTTP | code |
|---|---|---|
| `q` 为空 | 422 | `QUERY_REQUIRED` |

> 搜索基于 SQLite **FTS5 trigram** 分词（中文子串命中）〔技术方案 §1；R-23〕。

### 5.5 停止生成

**`POST /api/sessions/{session_id}/stop`**

请求：`{"thread_id":"th-8c21a"}`（可选，缺省停该会话当前活跃轮次）。

响应（200）：`{"stopped": true, "thread_id": "th-8c21a"}`

| 情况 | HTTP | code |
|---|---|---|
| 会话不存在 | 404 | `SESSION_NOT_FOUND` |
| 当前无进行中的生成 | 409 | `NO_ACTIVE_GENERATION` |

> 停止是 WebSocket `cancel` 消息的**HTTP 等价物**，供非 Web 客户端使用；停止后该轮消息状态落 `failed`（原因"用户已停止生成"），写审计〔CONTRACT §3.1〕。

### 5.6 WebSocket 主通道

#### 5.6.1 连接

```
WS /api/agents/{agent_id}/chat/ws?token=<jwt>
```

**连接参数**：

| 参数 | 必填 | 说明 |
|---|---|---|
| `token` | ✅ | access token。**token 走 query**（浏览器 WebSocket 无法自定义请求头）〔§4〕 |
| `thread_id` | — | 指定线程；缺省按 `session_key` 自动解析或新建 |
| `session_key` | — | 显式指定会话键（IM 通道会话复用时用） |
| `after_seq` | — | 断线重连时从此轨迹序号续传 |

**服务端校验顺序**：token 有效 → `purpose=access` → agent 归属校验 → 运行时��绪校验。

| 情况 | 关闭码 | 说明 |
|---|---|---|
| token 无效 / 过期 / `purpose` 不符 | **4001** | 鉴权失败〔§4；技术方案 §17.4〕 |
| 非该 agent 的 owner、无访问权 | **4003** | 越权 |
| agent 未装载 / 数据库未连接 / 运行时未就绪 | **1011** | 服务端错误 / 未就绪 |

> **这三个关闭码是前后端契约，禁止改码**；新增码需在 CONTRACT §7 登记〔技术方案 §17.4；CONTRACT §7.3.2〕。
> WS 鉴权失败同样返回**统一错误封套**（作为第一条 `error` 帧），然后以对应关闭码关闭〔CONTRACT §4.2〕。

#### 5.6.2 客户端 → 服务端

| 消息 | 载荷 | 说明 |
|---|---|---|
| `user_turn` | `{"content":"…","thread_id":"th-8c21a","attachments":[{"type":"file","file_id":"…","filename":"信用证.pdf"}]}` | 用户发言（主入口） |
| `ping` | `{"ts":1732492800}` | 心跳 |
| `subscribe` | `{"thread_id":"th-8c21a","after_seq":128}` | 订阅线程 / 轨迹续传 |
| `cancel` | `{"thread_id":"th-8c21a","turn_id":"tn-77a0"}` | 取消当前生成 |
| `steer_remove` | `{"message_id":"sm-9921"}` | 移除已排队的引导消息 |

#### 5.6.3 服务端 → 客户端

| 消息 | 载荷 | 说明 |
|---|---|---|
| `pong` | `{"ts":1732492801}` | 心跳应答 |
| `turn.started` | `{"turn_id":"tn-77a0","thread_id":"th-8c21a","message_id":"m-31ab","started_at":"…"}` | 本轮开始 |
| `turn.resumed` | `{"turn_id":"tn-77a0","pending_id":"<UUID>","thread_id":"th-8c21a"}` | 审批恢复后继续本轮 |
| `turn.ended` | `{"turn_id":"tn-77a0","status":"done","usage":{…},"ended_at":"…"}` | 本轮结束 |
| `steer.ack` | `{"message_id":"sm-9921"}` | 引导消息已确认 |
| `steer.queued` | `{"message_id":"sm-9921","queue_size":2}` | 引导消息已排队 |
| `steer.drained` | `{"queue_size":0}` | 队列已清空 |
| `steer.discarded` | `{"message_id":"sm-9921","reason":"session_closed"}` | 消息被丢弃 |
| `steer.removed` | `{"message_id":"sm-9921"}` | 移除成功 |
| `steer.rejected` | `{"message_id":"sm-9921","reason":"not_queued"}` | 被拒 |
| `steer.queue_snapshot` | `{"queue":[{"message_id":"sm-9921","content":"…"}]}` | 队列快照 |
| `error` | `{"error":{"code":"TOOL_GUARD_BLOCKED","message":"该命令已被安全护栏拦截，已拒绝执行","details":{}}}` | 错误（**统一封套**） |
| `done` | `{"turn_id":"tn-77a0","message_id":"m-31ab","usage":{…}}` | 完成 |

> **事件名禁止改名 / 删除 / 复用**〔CONTRACT §7.3.2〕。`turn.started` / `turn.resumed` / `turn.ended` / `steer.*` 是 WS 侧的生命周期事件；v1 SSE 的 `token` / `tool_call` / `approval` / `refs` / `done` / `error` 事件名在 v2 **继续沿用**〔CONTRACT §7.3.1〕，WS 内以 `chunk` 帧承载同语义内容：

```json
{"type": "token", "turn_id": "tn-77a0", "delta": "已完成信用证"}
{"type": "tool_call", "turn_id": "tn-77a0", "name": "search_knowledge", "args": {"query": "UCP600 交单期", "k": 8}, "call_id": "c-441"}
{"type": "approval", "turn_id": "tn-77a0", "approval_id": "<UUID>", "tool": "shell", "args": {"command": "ls -l"}}
{"type": "refs", "turn_id": "tn-77a0", "refs": [{"kb_id": "kb-trade-basics", "doc": "UCP600.pdf", "chunk": 12, "quote": "……"}]}
{"type": "done", "turn_id": "tn-77a0", "message_id": "m-31ab", "usage": {"total_tokens": 1592}}
```

#### 5.6.4 心跳与重连

| 项 | 约定 |
|---|---|
| 心跳 | 客户端每 **25 秒**发 `ping`；服务端回 `pong` |
| 超时 | 连续 **60 秒**未收到任何服务端帧 → 客户端主动关闭并重连 |
| 重连退避 | 1s → 2s → 4s → 8s → 16s → 32s → 60s 封顶（与通道退避一致〔CONTRACT §3.3〕） |
| 续传 | 重连时携带 `after_seq`（或 `Last-Event-ID` 语义），服务端从 `trajectory_events` 续推，不丢历史 |
| 关闭后 | 关闭码 4001 → 重新登录；4003 → 无权限，不再重试；1011 → 指数退避重试 |
| 幂等 | 同一 `turn_id` 重复 `user_turn` 服务端按幂等丢弃，避免重连重发导致重复消息 |

> **并发串行**：同一 `(agent_id, thread_id)` 串行执行；同一会话同一时刻只允许一次生成（`Processor.open_run` 占用）〔§1 `_thread_execution_lock`；CONTRACT §2.9 / §2.10〕。占用冲突 → 409 `SESSION_BUSY`。

### 5.7 SSE 帧格式

**统一帧格式**（所有 SSE 端点一致）〔§4 `api/routers/chat/sse.py:24`〕：

```
event: chunk
data: {"type":"token","turn_id":"tn-77a0","delta":"已完成"}

```

**终止帧**：

| 帧 | 含义 |
|---|---|
| `{"type":"done"}` | 正常结束 |
| `{"type":"error"}` | 出错结束 |
| `{"type":"done","hitl_paused":true}` | 本轮**挂起等待审批**（非错误；对应消息状态 `approval_wait`） |

---

## 6. 审批（HITL）

> 对应表 `approvals`。**审批单落库**（非内存），`pending_id` 为 **UUID4**，四态 `pending / approved / rejected / expired`〔PRD 决策 D9；技术方案 §11.3；CONTRACT §3.4〕。
> TTL **1800 秒**；启动时把仍 `pending` 的审批**一律置 `expired`**（不得因重启而被批准）〔CONTRACT F-04〕。

### 6.1 审批单列表与详情

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/approvals` | 审批单列表（分页；过滤 `status`（默认 `pending`）、`agent_id`、`thread_id`、`decision`） |
| GET | `/api/approvals/{pending_id}` | 审批单详情 |
| GET | `/api/approvals/{pending_id}/actions` | 待审动作明细（`action_requests` + `review_configs`） |

**详情响应（200）**：

```json
{
  "pending_id": "0f9a7b2e-3c41-4f88-9d0e-7b2c5a1e6f33",
  "agent_id": "a-7c31d9",
  "thread_id": "th-8c21a",
  "session_key": "web/a-7c31d9/u-8f2a1c",
  "user_id": "u-8f2a1c",
  "channel_type": "web",
  "status": "pending",
  "action_requests": [
    { "name": "shell", "args": { "command": "python scripts/report.py" }, "description": "执行报表脚本" }
  ],
  "review_configs": { "requires_approval": true, "category": "shell" },
  "ask_question_index": 0,
  "ask_answers": [],
  "created_at": "2026-11-25T10:20:00+08:00",
  "expires_at": "2026-11-25T10:50:00+08:00",
  "decided_at": null,
  "decided_by": null
}
```

| 情况 | HTTP | code |
|---|---|---|
| 审批单不存在 | 404 | `APPROVAL_NOT_FOUND` |
| 非归属用户查看他人审批单 | 403 | `APPROVAL_OWNER_MISMATCH` |

> **可见性**：只有审批单所属用户（或其 owner）可查看与决策；他人决策一律 403〔CONTRACT §3.4〕。
> **前端感知载荷**：`{pending_id, action_requests, review_configs}`〔§6 `api/routers/chat/history.py:512`〕。

### 6.2 决策（批准 / 拒绝 / 修改 / 答复）

**`POST /api/approvals/{pending_id}/decision`**

请求：

```json
{
  "decision": "approve",
  "reason": "已确认金额无误"
}
```

**决策类型**（四类，与 Octop 协议一致）〔§6 `infra/agent_mcp/protocol.py:68`；CONTRACT §3.4〕：

| `decision` | 含义 | 附加字段 | 结果 |
|---|---|---|---|
| `approve` | 批准，按原参数执行 | — | 工具执行 + 写审计 |
| `edit` | 修改参数后执行 | `args`（覆盖后的完整参数） | 工具按新参数执行 + 写审计 |
| `reject` | 拒绝，不执行 | `reason` | 不执行 + 写审计 |
| `respond` | 仅回答问题（追问型审批），不执行工具 | `answer` | 回注模型继续本轮 + 写审计 |

响应（200）：

```json
{
  "pending_id": "0f9a7b2e-3c41-4f88-9d0e-7b2c5a1e6f33",
  "status": "approved",
  "decided_at": "2026-11-25T10:21:14+08:00",
  "decided_by": "u-8f2a1c",
  "resume": true
}
```

| 情况 | HTTP | code |
|---|---|---|
| 审批单不存在 | 404 | `APPROVAL_NOT_FOUND` |
| 已被决策过 | 409 | `APPROVAL_ALREADY_DECIDED` |
| 决策类型非法 | 400 | `APPROVAL_DECISION_INVALID` |
| `edit` 未给 `args` | 400 | `APPROVAL_DECISION_INVALID` |
| 非归属用户决策 | 403 | `APPROVAL_OWNER_MISMATCH` |
| 审批已过期 | 409 | `APPROVAL_EXPIRED` |

### 6.3 审批恢复（SSE）

**`POST /api/agents/{agent_id}/chat/hitl/resume`** —— 审批决策后继续挂起的那一轮。

请求：

```json
{
  "thread_id": "th-8c21a",
  "pending_id": "0f9a7b2e-3c41-4f88-9d0e-7b2c5a1e6f33",
  "decisions": [
    { "decision": "approve", "reason": "已确认" }
  ]
}
```

响应：`text/event-stream`，帧格式见 §5.7。

| 情况 | HTTP | code |
|---|---|---|
| 审批单不存在 / 已解决 | SSE `error` 帧 | `APPROVAL_NOT_FOUND` / `APPROVAL_ALREADY_DECIDED` |
| 审批已过期 | SSE `error` 帧 | `APPROVAL_EXPIRED`（payload 含 `hitl.expired`）〔§6〕 |
| 决策不合法 | **400** | `APPROVAL_DECISION_INVALID`〔§6 `coordinator.py:226`〕 |

### 6.4 超时与状态语义

| 状态 | 触发 | 系统行为 |
|---|---|---|
| `pending` | 命中审批门控，建单（UUID，`status=pending`） | 本轮生成**挂起**，消息状态 `approval_wait` |
| `approved` | 用户批准 / 修改后批准 | 执行工具 + 写审计 |
| `rejected` | 用户拒绝 | **不执行** + 写审计；模型收到"用户已拒绝" |
| `expired` | TTL 1800 秒到期（惰性 GC）/ 会话结束 / 生成被取消 / **进程重启** | **不执行** + 写审计（fail-closed）〔F-03 / F-04〕 |

**超时自动拒绝（fail-closed）**：

- 审批单 TTL 到期 → `expired`，**按拒绝处理**，写审计，回注模型"审批超时，已拒绝执行"〔CONTRACT F-03；AC-05〕。
- **Web 前端交互超时 5 分钟**即提示用户"审批已超时，将被拒绝"；此为**交互提示**常量，与审批单 TTL 1800 秒是**两个不同常量**，不得混用〔CONTRACT §3.1〕。
- 错误码：**`APPROVAL_TIMEOUT`**（HTTP 403，含义"审批超时，已拒绝执行"）。

**槽位唯一性**：`session_key + thread_id + agent_id` 唯一——同一槽位不重复建单；同动作幂等（JSON 规范化比较）〔§6 `_same_pause_slot` / `_actions_equivalent`；CONTRACT §3.4〕。

**自动批准的边界**：会话级自动批准**最多 8 轮**；**命令护栏命中永不自动批准**〔§6 `coordinator.py:150,80`；CONTRACT F-11〕。

**IM 侧二次校验**（Telegram 按钮）：拒绝原因枚举 `owner_changed` / `thread_rebound` / `model_unavailable` / `pending_expired_or_resolved` / `question_index_changed` / `user_mismatch`；群聊放宽 thread 严格校验〔§5 `:340`〕。

---

## 7. 记忆与技能

### 7.1 记忆（Layer 3 独立记忆库）

> **长期记忆不存控制面**：写在 Layer 3 独立记忆库（SQLite `{workspace}/memory.sqlite`；PG 下同 DSN + `schema agent_<id>`），控制面**不建** `memories` 表〔PRD FR-05；技术方案 §3.1 / §6.3〕。
> 记忆随专家工作区导出迁移（JSONL）。专家软删时记忆保留（30 天后清理）〔CONTRACT §3.2〕。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/agents/{agent_id}/memories` | 长期记忆列表（分页；过滤 `kind`、`q`） |
| DELETE | `/api/agents/{agent_id}/memories/{memory_id}` | 删除单条记忆 |
| POST | `/api/agents/{agent_id}/memories` | 手动写入一条记忆 `{"content":"…","kind":"long_term"}` |
| GET | `/api/agents/{agent_id}/memories/export` | 导出为 JSONL（随工作区迁移用），`Content-Type: application/x-ndjson` |
| POST | `/api/agents/{agent_id}/memories/import` | 导入 JSONL（`{"content_type":"application/x-ndjson"}` 或直接文本体） |
| GET | `/api/agents/{agent_id}/memories/search` | 记忆检索 `?query=…&k=8` |

| 情况 | HTTP | code |
|---|---|---|
| 专家不存在 | 404 | `AGENT_NOT_FOUND` |
| 记忆不存在 | 404 | `MEMORY_NOT_FOUND` |
| 导入格式非法 | 422 | `MEMORY_IMPORT_INVALID` |

> 检索基于 FTS5 trigram + 时间分；中文子串查询可命中〔R-23〕。
> 专家可自主调用 `memory_write` / `memory_search` 工具；长期记忆召回以**可开关**方式注入上下文（`memory_recall_enabled`），默认开〔PRD FR-05；技术方案 §5.1〕。

### 7.2 技能（文件面）

> 技能 = 文件系统 `~/.waimaoban/skills/<slug>/SKILL.md`；控制面只存 `skill_packages` 元数据〔技术方案 §6.3；PRD FR-08〕。
> **技能本身不注册工具**：工具只来自内置工具集 + 插件 + 连接器/MCP〔§7；技术方案 §15.4〕。

#### 7.2.1 列表与详情

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/skills` | 已安装技能列表（分页；过滤 `enabled`、`q`、`source`） |
| GET | `/api/skills/{skill_id}` | 技能元数据 |
| GET | `/api/skills/{skill_id}/skill.md` | **查看 SKILL.md 原文**（`text/markdown`，含 frontmatter） |
| PATCH | `/api/skills/{skill_id}` | 启停 `{"enabled": false}` / 改名 / 改描述 |
| DELETE | `/api/skills/{skill_id}` | 卸载（删除目录） |

**列表响应**：

```json
{
  "items": [
    {
      "skill_id": "sk-doc-check",
      "name": "单证审核",
      "description": "核对信用证、商业发票、装箱单、提单之间的字段一致性",
      "slug": "doc-check",
      "enabled": true,
      "source": "bundled",
      "emoji": "📄",
      "label": { "zh": "单证审核", "en": "Doc Check" },
      "path": "~/.waimaoban/skills/doc-check/SKILL.md",
      "updated_at": "2026-11-25T09:00:00+08:00"
    }
  ],
  "total": 9,
  "page": 1,
  "page_size": 20
}
```

| 情况 | HTTP | code |
|---|---|---|
| 技能不存在 | 404 | `SKILL_NOT_FOUND` |
| 已安装同名技能 | 409 | `SKILL_ALREADY_INSTALLED` |

#### 7.2.2 安装

**`POST /api/skills`** —— 三种安装来源共用同一套校验与提交逻辑〔§7 `infra/skills/install.py`；技术方案 §15.2〕。

| 来源 | 请求字段 | 说明 |
|---|---|---|
| **目录** | `{"source":"directory","path":"/data/skills/my-skill"}` | 复制目录 → 规范化 → 落 `skills/<slug>/` |
| **ZIP** | `{"source":"zip","filename":"skill.zip"}` + multipart 文件 | 六项安全校验 → 解压 → 规范化 |
| **市场 URL** | `{"source":"market","slug":"doc-check"}` 或 `{"source":"url","url":"https://…/skill.zip"}` | 走市场 HTTP 契约下载后同 ZIP 路径 |

响应（201）：

```json
{ "skill_id": "sk-my-skill", "slug": "my-skill", "name": "我的技能", "installed": true, "warnings": [] }
```

**ZIP 安全校验（缺一即拒）**〔§7 `:202-229`；技术方案 §10.4；CONTRACT F-13〕：

| # | 检查项 | 阈值 |
|---|---|---|
| 1 | 条目数 | ≤ 2000 |
| 2 | 解压总量 | ≤ 64 MiB |
| 3 | 压缩比（zip bomb） | 单成员 > 1 MiB 且压缩比 > 100 → 拒 |
| 4 | 符号链接 / 非普通文件 | 一律拒 |
| 5 | 加密条目（`flag_bits & 0x1`） | 拒 |
| 6 | 路径逃逸 | 禁绝对路径 / `..` / 反斜杠 / `\x00` / Windows 盘符 |

补充：必须有根 `SKILL.md` 且 UTF-8；slug 禁空、禁以 `.` 开头、禁含 `/` `\`；目录读取禁符号链接。

| 情况 | HTTP | code |
|---|---|---|
| ZIP 未通过安全校验 | 422 | `SKILL_PACKAGE_INVALID` |
| 正文命中"忽略指令 / 索取密钥 / 指向 secrets 目录" | 422 | `SKILL_SCAN_BLOCKED`（**拒绝安装**）〔F-14〕 |
| 缺 `name` / `description` | 422 | `SKILL_FRONTMATTER_INVALID` |
| 市场不可用 | 502 | `SKILL_MARKET_UNAVAILABLE` |

> **安装前静态扫描**（`skill_scan` 分片，默认启用）：命中即拒，不做"先装后告警"〔技术方案 §11.1〕。

#### 7.2.3 技能市场检索

**`GET /api/skill-market/search`** —— `?query=单证&page=&page_size=` → 标准分页结构。

**`GET /api/skill-market/showcase`** —— `?kind=hot|featured|newest|recommended|trending|paid`。

市场 HTTP 契约〔§7 `docs/skill-market.md`；技术方案 §15.3〕：

| 端点 | 用途 |
|---|---|
| `{SKILL_MARKET_ORIGIN}/api/v1/search` | 搜索 |
| `{SKILL_MARKET_ORIGIN}/api/v1/showcase/{hot,featured,newest,recommended,trending,paid}` | 六个榜单 |
| `{SKILL_MARKET_ORIGIN}/api/v1/download?slug=` | 下载 |

约束：搜索超时 **10s** / 下载超时 **30s**；JSON ≤ **4 MiB**；ZIP ≤ **32 MiB**；UA `waimaoban-skillhub-market/1.0`。

> **市场默认关闭**：需管理员显式配置 `SKILL_MARKET_ORIGIN`；未配置时技能页只显示"本地目录 / ZIP 安装"两个入口〔技术方案 §15.3；NFR-04〕。

#### 7.2.4 SKILL.md frontmatter 规范

```markdown
---
name: 单证审核
description: 核对信用证、商业发票、装箱单、提单之间的字段一致性
metadata:
  octop:
    emoji: "📄"
    icon_url: ""
    label:
      zh: "单证审核"
      en: "Doc Check"
    summary:
      zh: "外贸单证跨单证勾稽比对"
      en: "Cross-document reconciliation for trade docs"
    source: "bundled"
    display_name: "单证审核技能"
    requires: []
removed: false
---
```

| 字段 | 必填 | 约束 |
|---|---|---|
| `name` | ✅ | ≤ 40 字符 |
| `description` | ✅ | ≤ 200 字符 |
| `metadata.octop.emoji` / `icon_url` / `label{zh,en}` / `summary{zh,en}` / `source` / `display_name` / `requires` | — | 展示与依赖声明 |
| `removed` | — | 顶层标记，技能下架 |

解析规则：去 BOM；**frontmatter 不必在首行**（允许前置空行 / HTML 注释）；YAML 解析失败 → **视为无 frontmatter**；缺 `name` / `description` → 拒绝安装〔§7；技术方案 §15.1〕。

---

## 8. 知识库（RAG）

> 对应表 `knowledge_bases` / `knowledge_documents`。向量 sidecar 落文件面 `~/.waimaoban/knowledge/<kb_id>/index.sqlite`（PG 走 `public.knowledge_chunks`）〔技术方案 §14.4〕。
> **知识库默认工具触发式检索**：不自动注入上下文，由模型主动调 `search_knowledge(query, k)`；可选开关 `knowledge_auto_inject` 切自动注入，默认**关闭**〔PRD FR-09；技术方案 §5.1〕。

### 8.1 知识库 CRUD

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/knowledge-bases` | 知识库列表（分页；过滤 `shared`、`default_open`、`q`） |
| POST | `/api/knowledge-bases` | 新建 `{"name":"公司产品与报价规则","description":"…","shared":false,"default_open":false}` |
| GET | `/api/knowledge-bases/{kb_id}` | 详情（含 `embedding_model`、`embedding_dim`、`doc_count`） |
| PATCH | `/api/knowledge-bases/{kb_id}` | 更新（改名 / 描述 / `shared` / `default_open`） |
| DELETE | `/api/knowledge-bases/{kb_id}` | 删除知识库（连带文档与向量索引） |

| 情况 | HTTP | code |
|---|---|---|
| 知识库不存在 | 404 | `KB_NOT_FOUND` |
| 同名（同一 owner）已存在 | 409 | `KB_NAME_DUPLICATED` |
| 修改他人共享库 | 403 | `KB_SHARED_READONLY` |

> 可见性：本人 + `shared=1` 的共享库 + 用户组授权（`resource_group_grant`）；管理员可见全部〔PRD FR-17；§8 `:89-93`〕。

### 8.2 文档上传与摄取状态

**`POST /api/knowledge-bases/{kb_id}/documents`** —— 上传文档（multipart，`file` 可重复）。

支持格式：`.txt .md .markdown .rst .log`（纯文本）、`.json .html .csv .tsv`（结构化）、`.pdf`（pymupdf）、`.docx`（python-docx）、`.wps .doc`、`.pptx`、`.xlsx .xlsm`（openpyxl）、`.xls`（xlrd）、图片 `.png .jpg .jpeg .tiff .bmp`（OCR）；编码 utf-8-sig → gb18030 兜底〔§8 `infra/knowledge/parse.py:32`；技术方案 §14.1〕。

响应（202，异步摄取）：

```json
{
  "job_id": "kj-2b81c4",
  "kb_id": "kb-trade-basics",
  "documents": [
    { "document_id": "doc-91af", "path": "产品目录.pdf", "filename": "产品目录.pdf", "byte_size": 482913, "content_hash": "sha256:…", "status": "processing", "chunk_count": 0, "error_message": null }
  ]
}
```

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/knowledge-bases/{kb_id}/documents` | 文档列表与摄取状态（分页；过滤 `status`） |
| GET | `/api/knowledge-bases/{kb_id}/documents/{document_id}` | 文档详情（含 `status`、`chunk_count`、`error_message`） |
| DELETE | `/api/knowledge-bases/{kb_id}/documents/{document_id}` | 删除文档及其分块 |
| GET | `/api/kb-jobs/{job_id}` | 摄取任务状态查询 |

**摄取状态机**：`pending → processing → ready` / `failed`。

| 情况 | HTTP | code |
|---|---|---|
| 知识库不存在 | 404 | `KB_NOT_FOUND` |
| 文档不存在 | 404 | `KB_DOCUMENT_NOT_FOUND` |
| 同路径文档已存在 | 409 | `KB_DOCUMENT_DUPLICATED` |
| 文档未就绪 | 409 | `KB_DOCUMENT_NOT_READY` |
| 格式不支持 | 415 | `KB_UNSUPPORTED_FORMAT` |
| 超出上传上限 | 413 | `PAYLOAD_TOO_LARGE` |

> **分块**：默认 **800 字符 / overlap 120** 的固定字符窗口；**合同 / 单证类长文档按段落切**（条款边界优先）〔技术方案 §14.2；PRD FR-09〕。
> **Embedding**：本地 **ONNX 默认**（数据不出门），远程可选（batch ≤ 20，按 `index` 重排并校验重复/缺失，**任一异常整体失败**）〔F-12；技术方案 §14.3〕。

### 8.3 检索

**`POST /api/knowledge-bases/search`**

请求：

```json
{
  "kb_ids": ["kb-trade-basics"],
  "query": "这个型号 FOB 上海最低多少",
  "k": 8
}
```

**`k` 取值范围 1..20，默认 8**〔§8 `knowledge/tools.py:101-119`；技术方案 §14.5〕。越界 → 422 `KB_K_INVALID`。

响应（200）：

```json
{
  "items": [
    {
      "kb_id": "kb-trade-basics",
      "document_id": "doc-91af",
      "doc": "产品报价规则.md",
      "chunk": 12,
      "quote": "型号 X-200 FOB 上海最低 12.8 美元，低于此价需老板确认。",
      "score": 0.86,
      "ordinal": 12,
      "meta": { "title": "报价底线", "section": "2026 版" }
    }
  ],
  "total": 8,
  "page": 1,
  "page_size": 8,
  "context_budget_chars": 6000
}
```

**`GET /api/knowledge-bases/{kb_id}/search`** —— 单库检索便捷形式：`?query=…&k=8`。

**引用溯源返回结构**（回答必须带来源编号）〔技术方案 §14.6〕：

```json
{
  "refs": [
    { "kb_id": "kb-trade-basics", "doc": "采购合同.pdf", "chunk": 12, "quote": "……FOB Shanghai……" }
  ]
}
```

| 字段 | 约定 |
|---|---|
| `doc` | 文件名；无文件名时用"未命名文档" |
| `chunk` | 块序号，**从 1 开始** |
| `quote` | 命中片段，单行截断 **180 字符** |

回答正文末尾附引用编号：`来源[1] 采购合同.pdf 第12段`。

> **不得编造**：库已就绪但未命中时必须明确回答"**知识库中没有相关内容**"；库未绑定时回答"本轮没有绑定知识库。"；检索异常时回答"知识库检索失败，请稍后重试。"〔技术方案 §14.5；AC-04；CONTRACT F-17〕。
> 检索权限：admin → 全部；否则仅 `status=="ready"` 且非目录的文档〔§8 `:89-93, :110-114`〕。

### 8.4 专家绑定

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/agents/{agent_id}/knowledge-bases` | 该专家绑定的知识库列表 |
| PUT | `/api/agents/{agent_id}/knowledge-bases` | 绑定 `{"kb_ids":["kb-trade-basics"]}`（写 `agents.knowledge_base_ids`） |
| DELETE | `/api/agents/{agent_id}/knowledge-bases/{kb_id}` | 解绑 |

> **未绑定知识库时 `search_knowledge` 工具不注册**——模型看不到该工具，不会误检索〔PRD FR-09〕。

---

## 9. 通道（channels）

> 对应表 `channels`。通道为**可插拔适配器**：Telegram 官方 Bot API（长轮询）、微信（非官方协议，独立 adapter + wechaty 子进程）〔PRD FR-11；技术方案 §16〕。
> 通道类型 `channels.kind` 取值：`telegram` / `wechat`（可扩展）。

### 9.1 CRUD

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/channels` | 通道列表（分页；过滤 `kind`、`enabled`、`agent_id`） |
| POST | `/api/channels` | 创建通道 |
| GET | `/api/channels/{channel_id}` | 详情（含状态与租约字段） |
| PATCH | `/api/channels/{channel_id}` | 更新（改名 / 改配置 / 启停 / 换绑专家） |
| DELETE | `/api/channels/{channel_id}` | 删除（**一并删除凭据**）〔CONTRACT §3.3〕 |
| POST | `/api/channels/{channel_id}/test` | 测试发送 |
| POST | `/api/channels/{channel_id}/bind-agent` | 绑定专家 `{"agent_id":"a-7c31d9"}` |
| POST | `/api/channels/{channel_id}/unbind-agent` | 解绑专家 |

**创建请求**：

```json
{
  "kind": "telegram",
  "name": "业务一部 Telegram",
  "agent_id": "a-7c31d9",
  "config": { "bot_token": "123456:ABC-DEF…", "allowed_user_ids": [123456789], "poll_timeout": 30 },
  "enabled": true
}
```

> **凭据不落明文**：`config` 中的 token 等敏感字段随通道配置加密存储（Fernet `connector` 用途分钥），读接口**只回掩码**〔PRD FR-18〕。
> **通道绑定一个本地用户**：`channels.user_id` 决定 IM 入站消息归属；IM 平台身份 ≠ `users.id`，未映射的 subject 一律按绑定用户处理并在审计记录 subject_id〔技术方案 §16.4〕。

### 9.2 状态与租约字段可见性

**`GET /api/channels/{channel_id}`** 响应：

```json
{
  "channel_id": "ch-3a2f91",
  "kind": "telegram",
  "name": "业务一部 Telegram",
  "agent_id": "a-7c31d9",
  "user_id": "u-8f2a1c",
  "enabled": true,
  "status": "connected",
  "config": { "bot_token": "123456:****", "allowed_user_ids": [123456789] },
  "runtime_lease_owner": "waimaoban-pid-4180",
  "runtime_lease_until": "2026-11-25T10:32:40+08:00",
  "runtime_generation": 3,
  "last_error": null,
  "created_at": "2026-11-20T14:00:00+08:00"
}
```

| 字段 | 可见性 | 说明 |
|---|---|---|
| `status` | ✅ 可见 | `configuring` / `connecting` / `connected` / `reconnecting` / `disabled`〔CONTRACT §3.3〕 |
| `runtime_lease_owner` | ✅ 可见 | 当前持有租约的实例标识 |
| `runtime_lease_until` | ✅ 可见 | 租约到期时间 |
| `runtime_generation` | ✅ 可见 | 世代号；通道配置变更时作废旧代租约〔技术方案 §12.4〕 |
| `runtime_lease_token` | ❌ **不回显** | 租约令牌，**永不返回给客户端** |

> **租约机制**：`LEASE_SECONDS=90` / `RENEW_SECONDS=30` / `RECONCILE_SECONDS=25`（对账 ±5s 抖动）〔§5 `infra/db/lease.py`；技术方案 §12.1〕。启用通道前必须 claim 租约，失败即本实例不接管〔CONTRACT §3.3〕。
> **多实例一致性**：同一通道同一时刻只被一个实例消费（AC-09）。

### 9.3 测试发送

**`POST /api/channels/{channel_id}/test`**

请求：`{"text":"测试消息：外贸伴通道连通性检查"}`

响应（200）：

```json
{ "delivered": true, "channel_id": "ch-3a2f91", "message_id": "m-77a0", "text": "测试消息：外贸伴通道连通性检查" }
```

| 情况 | HTTP | code |
|---|---|---|
| 通道不存在 | 404 | `CHANNEL_NOT_FOUND` |
| 通道未连接 | 409 | `CHANNEL_NOT_CONNECTED` |
| 凭据无效 | 403 | `CHANNEL_CREDENTIAL_INVALID` |
| 触发限流 | 429 | `CHANNEL_RATE_LIMITED` |
| 未注册的驱动类型 | 409 | `CHANNEL_DRIVER_NOT_REGISTERED`（保持 `configuring`，**不访问外网**）〔F-18〕 |

> **限流**：单 chat **1 req/s**（Telegram）；单用户 **60 秒最多 10 条**〔§5 `:243`；CONTRACT §3.3〕。
> **发送前不先发 typing 提示**（抄 Octop：提示本身拖慢响应）〔§5 `:243-244`〕。
> **微信风险声明**：非官方协议存在账号封禁风险，仅建议自用小流量；设置页常驻展示该声明〔PRD 决策 D3；技术方案 §16.6〕。

---

## 10. 定时任务（cron）

> 对应表 `cron_jobs`。调度器 APScheduler `AsyncIOScheduler`，与 API **同一事件循环**；默认时区 **Asia/Shanghai**〔PRD FR-12；技术方案 §13.1〕。

### 10.1 CRUD

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/cron-jobs` | 任务列表（分页；过滤 `agent_id`、`enabled`、`task_type`） |
| POST | `/api/cron-jobs` | 创建任务（见 §10.2 / §10.3 两种创建方式） |
| GET | `/api/cron-jobs/{cron_id}` | 详情 |
| PATCH | `/api/cron-jobs/{cron_id}` | 更新（改名 / 改提示词 / 改 trigger / 启停） |
| DELETE | `/api/cron-jobs/{cron_id}` | 删除 |
| POST | `/api/cron-jobs/{cron_id}/run-now` | 立即执行一次 |
| POST | `/api/cron-jobs/reload` | 热重建调度（备份恢复后用，**不重启进程**） |

> ⚠️ **定时任务列表仅 owner 可见，管理员也返回空**〔§2 `docs/api.md:287`；PRD FR-17〕。管理员的运维入口是审计与运行状态，不提供他人任务内容。

### 10.2 创建（trigger 表达式）

请求：

```json
{
  "name": "每日汇率中间价推送",
  "agent_id": "a-7c31d9",
  "trigger": "cron:0 8 * * *",
  "prompt": "读取今日美元/人民币中间价，若波动超过 0.5% 则推送给我。",
  "task_type": "agent",
  "session_key": "web/a-7c31d9/u-8f2a1c",
  "fresh_thread": false,
  "model": "deepseek-chat",
  "mcp_servers": [],
  "enabled": true
}
```

**Trigger 语法**〔§9 `infra/cron/trigger.py:77`；技术方案 §13.2〕：

| 形式 | 语法 | 说明 |
|---|---|---|
| `interval` | `interval:<秒>` | 秒数必须 **> 0** |
| `cron` | `cron:<Unix 5 字段>` | 分 时 日 月 周；**周字段 0 = 周日** |
| `date` | `date:<ISO>` | 一次性指定时刻（如 `date:2026-11-25T18:00:00+08:00`） |

> **周起始日**：存储层 trigger 一律 **0 = 周日**；Web 端展示用"周一/周二…"文字，避免歧义〔技术方案 §13.2；规避 v1 的 0=周一 表述漂移〕。
> **misfire 宽限**：周期任务 **60 秒**，一次性任务 **24 小时**；一次性任务过期按 `one_shot_disposition` 处置（`schedule` / `close` / `miss`）〔§9 `:17-19,119`〕。

**创建响应（201）**：

```json
{
  "cron_id": "cj-88b1a7",
  "name": "每日汇率中间价推送",
  "agent_id": "a-7c31d9",
  "trigger": "cron:0 8 * * *",
  "prompt": "读取今日美元/人民币中间价，若波动超过 0.5% 则推送给我。",
  "task_type": "agent",
  "enabled": true,
  "next_run_at": "2026-11-26T08:00:00+08:00",
  "last_run_at": null,
  "last_status": null,
  "last_error": null,
  "run_lease_owner": null,
  "run_lease_until": null,
  "created_at": "2026-11-25T10:30:00+08:00"
}
```

| 情况 | HTTP | code |
|---|---|---|
| 任务不存在 | 404 | `CRON_NOT_FOUND` |
| trigger 非法 | 422 | `CRON_TRIGGER_INVALID` |
| 提示词暗示需要人工确认 | 422 | `CRON_REQUIRES_INTERACTION`（"定时任务不能等待人工审批"）〔技术方案 §11.4〕 |
| `task_type=agent` 且绑定了 `require_approval` 工具 | 422 | `CRON_REQUIRES_INTERACTION` |

### 10.3 自然语言建任务

**`POST /api/cron-jobs`** 亦接受自然语言描述（`natural_language` 字段），由 LLM 解析为 trigger，**解析结果返回给用户确认后再落地**〔PRD FR-12〕。

请求：

```json
{
  "name": "本周询盘跟进汇总",
  "agent_id": "a-7c31d9",
  "natural_language": "每周五下午 5 点汇总我本周的询盘跟进情况",
  "prompt": "汇总本周询盘跟进情况",
  "task_type": "agent"
}
```

**首次响应（200，不落地）**：

```json
{
  "confirmed": false,
  "parsed": {
    "trigger": "cron:0 17 * * 5",
    "human_readable": "每周五 17:00",
    "timezone": "Asia/Shanghai",
    "natural_language": "每周五下午 5 点汇总我本周的询盘跟进情况"
  },
  "next_run_at": "2026-11-27T17:00:00+08:00",
  "notice": "解析结果请确认后再保存。"
}
```

带 `"confirm": true` 再次提交即创建（201，返回 §10.2 结构）。

| 情况 | HTTP | code |
|---|---|---|
| 无法解析为合法 trigger | 422 | `CRON_NATURAL_PARSE_FAILED`（"无法把这句话解析成定时规则，请换一种说法或直接填写触发条件"） |

### 10.4 立即执行

**`POST /api/cron-jobs/{cron_id}/run-now`**

请求：`{"skip_lease": false}`（`skip_lease=true` 仅管理员可用，用于排障，会写审计）。

响应（200）：

```json
{ "cron_id": "cj-88b1a7", "started": true, "started_at": "2026-11-25T10:31:12+08:00" }
```

| 情况 | HTTP | code |
|---|---|---|
| 上一次仍在执行（抢占失败） | 409 | `CRON_ALREADY_RUNNING`（"任务已在其它实例运行"）〔技术方案 §12.3〕 |
| 租约丢失（执行被取消） | 409 | `CRON_LEASE_LOST` |
| 执行超时（300 秒） | 504 | `CRON_TIMEOUT` |
| 任务命中审批门控 | 403 | `CRON_HITL_UNSUPPORTED`（"定时任务场景不支持人工审批"）〔F-10；PRD FR-12〕 |

### 10.5 租约字段与并发语义

| 字段 | 可见性 | 说明 |
|---|---|---|
| `run_lease_owner` | ✅ 可见 | 当前持有执行租约的实例 |
| `run_lease_until` | ✅ 可见 | 租约到期时间 |
| `run_lease_token` | ❌ **不回显** | 本次租约令牌，永不返回客户端 |

| 机制 | 行为 |
|---|---|
| 抢占 | **条件 UPDATE**：仅当 `run_lease_until IS NULL OR run_lease_until < now` 才写入 owner/token/until〔§9 `cron.py:219`〕 |
| 续租 | 执行期间后台每 **30 秒**续租 |
| **丢租约即取消执行** | 续租失败 → **取消正在执行的任务**，不写结果〔技术方案 §12.3；AC-09〕 |
| 落结果校验令牌 | token 不符 → 拒绝写入并报 `CRON_ALREADY_RUNNING`〔§9 `cron/job.py:79`〕 |
| claim 失败即跳过 | 不排队、不重试，记"上一次还在执行" |
| 对账 | 每 **25 秒 + rand(0,5)** 与 DB 对账：补挂 / 移除 / 补跑（受 60s 宽限约束）〔§9 `manager.py:162`〕 |

> **cron 场景不支持 HITL**：命中审批门控的工具**一律拒绝**并写审计，**不挂起等待**〔F-10；技术方案 §11.4〕。
> **投递**：`run_in_session(agent_id, session_key)`——**会话锁内执行**；`fresh_thread=true` → 每次新线程；否则绑最近线程；`task_type=text` 直接产出文本，`agent` 走完整 Agent 循环〔§9 `delivery.py:52`〕。

---

## 11. 连接器与 MCP

### 11.1 连接器 CRUD

> 对应表 `connectors`。凭据 Fernet 加密后存 `connectors.credential_blob`（BLOB），密钥本体存 `secrets` 表；表另含 `credential_expires_at`、`status`、`shared`、`config_json`〔PRD FR-10 / FR-18〕。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/connectors` | 连接器列表（分页；过滤 `kind`、`status`、`shared`） |
| POST | `/api/connectors` | 创建 |
| GET | `/api/connectors/{connector_id}` | 详情（**不回显凭据**） |
| PATCH | `/api/connectors/{connector_id}` | 更新（改名 / 改配置 / 启停 / 共享） |
| DELETE | `/api/connectors/{connector_id}` | 删除（连带清除凭据） |
| PUT | `/api/connectors/{connector_id}/credential` | 录入凭据 `{"api_key":"…"}` / `{"username":"…","password":"…"}` / `{"access_token":"…"}` |
| DELETE | `/api/connectors/{connector_id}/credential` | 清除凭据 |
| POST | `/api/connectors/{connector_id}/test` | 连通性测试 |
| GET | `/api/connectors/{connector_id}/auth-url` | 取 OAuth 授权链接 `{"url":"https://…","state":"…"}` |
| GET | `/api/connectors/oauth-callback` | **OAuth 回调（豁免鉴权）**：第三方重定向到此，携带 `code` 与 `state` |

**创建请求**：

```json
{
  "kind": "exchange_rate_api",
  "display_name": "企业汇率 API",
  "shared": false,
  "config": { "base_url": "https://api.example-fx.com", "pairs": ["USD/CNY"] },
  "credential": { "api_key": "fx-xxxxxxxx" }
}
```

**列表响应**：

```json
{
  "items": [
    {
      "connector_id": "cn-4d2e80",
      "instance_id": "inst-4d2e80",
      "kind": "exchange_rate_api",
      "display_name": "企业汇率 API",
      "status": "active",
      "shared": false,
      "mcp_server_name": null,
      "has_credential": true,
      "credential_masked": "fx-****ab12",
      "credential_expires_at": null,
      "config": { "base_url": "https://api.example-fx.com", "pairs": ["USD/CNY"] },
      "created_at": "2026-11-25T09:45:00+08:00"
    }
  ],
  "total": 3,
  "page": 1,
  "page_size": 20
}
```

| 情况 | HTTP | code |
|---|---|---|
| 连接器不存在 | 404 | `CONNECTOR_NOT_FOUND` |
| 解密失败 | 500 | `DECRYPT_FAILED`（"凭据无法解密，请重新授权"）〔F-15；AC-12〕 |
| 凭据已过期 | 401 | `CREDENTIAL_EXPIRED`（"连接器凭据已过期，请重新授权"） |
| OAuth `state` 非法 / 已使用 | 400 | `OAUTH_STATE_INVALID`（"授权状态校验失败或已被使用，请重新发起授权"）〔PRD FR-18 一次性消费〕 |
| OAuth 回调失败 | 400 | `OAUTH_CALLBACK_FAILED` |
| 测试失败 | 502 | `CONNECTOR_TEST_FAILED` |

> **`state` 一次性消费**：用后即焚，重复使用直接拒绝；启用 **PKCE**；access token 到期自动刷新，刷新失败标记 `status="reauth_required"` 并提示中文文案〔PRD FR-18〕。
> **连接器凭据可共享**：`shared=1` 时对同实例用户可见，**凭据本身永不可见**〔PRD FR-17 / FR-18〕。

### 11.2 MCP 服务与工具发现

> v2 视 MCP server 为 `connectors` 的一种 kind（`mcp`），也可独立登记于 `mcp_servers` 表〔技术方案 §6.2〕。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/mcp-servers` | MCP server 列表（分页） |
| POST | `/api/mcp-servers` | 登记 `{"name":"erp-mcp","transport":"stdio","command":"npx @acme/erp-mcp","args":[],"env":{},"url":null}` |
| GET | `/api/mcp-servers/{server_id}` | 详情 |
| PATCH | `/api/mcp-servers/{server_id}` | 更新 / 启停 |
| DELETE | `/api/mcp-servers/{server_id}` | 删除 |
| POST | `/api/mcp-servers/{server_id}/test` | 连接测试 → **返回发现的工具列表** |
| GET | `/api/mcp-servers/{server_id}/tools` | 工具列表（`?refresh=true` 重新发现） |
| PUT | `/api/mcp-servers/{server_id}/tools` | **工具白名单** `{"allowed":["query_order"],"denied":["delete_order"]}` |
| PUT | `/api/mcp-servers/{server_id}/agents` | 绑定/解绑专家 `{"agent_ids":["a-7c31d9"]}` |

`transport` 取值：`stdio` / `http`（含 SSE）〔PRD FR-10〕。

**工具发现响应**：

```json
{
  "server_id": "mcp-erp",
  "ok": true,
  "tools": [
    { "name": "query_order", "description": "按订单号查询订单", "input_schema": { "type": "object", "properties": { "order_no": { "type": "string" } } }, "allowed": true },
    { "name": "delete_order", "description": "删除订单", "input_schema": {}, "allowed": false }
  ],
  "latency_ms": 240
}
```

| 情况 | HTTP | code |
|---|---|---|
| MCP server 不存在 | 404 | `MCP_SERVER_NOT_FOUND` |
| 连接失败 / 工具发现失败 | 502 | `MCP_DISCOVERY_FAILED` |
| 工具不在白名单内 | 403 | `MCP_TOOL_NOT_ALLOWED`（"该工具不在允许清单内，已拒绝调用"） |
| 传输方式非法 | 422 | `MCP_TRANSPORT_INVALID` |
| 未登记权限键 | 500 | `PERMISSION_KEY_UNREGISTERED`（**立即 `RuntimeError`**，防拼写错误静默放权）〔F-09〕 |

> **MCP 工具同样受护栏与审批约束**（CONTRACT T-10）。MCP 工具不自动进入白名单——**默认全部拒绝**，需显式加入 `allowed`。
> **工具白名单上限 64**（审批会话内允许的工具数上限）〔§1 `security/hitl_session.py:21`〕。

---

## 11.8 外贸全流程能力（开发信 / 询盘 / 跟单 / 客诉）

> 对应 FR-20 / FR-21 / FR-22，需求来源见 `docs/business/外贸全流程能力蓝图.md`。所有写操作**不自动外发**：开发信发送与询盘回复均需人工确认〔FR-20 / FR-21〕。

#### 开发信（FR-20）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET/POST | /api/trade/devmail/sequences | 序列列表 / 创建序列{name, contact_ids[], steps[{day_offset, angle, template_id}]} |
| GET/PATCH/DELETE | /api/trade/devmail/sequences/{id} | 详情 / 更新 / 删除 |
| POST | /api/trade/devmail/drafts | 生成开发信草稿{contact_id, product_ref, language} → 返回正文、占位符缺口、风险措辞列表 |
| POST | /api/trade/devmail/sends | 发送已确认草稿{draft_id, confirmed:true} → 写入发送记录并按客户时区排期 |
| GET | /api/trade/devmail/stats | 效果统计（打开率 / 回复率 / 退信率，按周） |

#### 询盘（FR-21）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | /api/trade/inquiries | 询盘列表（按状态、类型、来源、国家、业务员筛选） |
| GET | /api/trade/inquiries/{id} | 详情（含分类判定理由与置信度） |
| POST | /api/trade/inquiries/{id}/classify | 重新分类（返回 type / reason / confidence） |
| GET | /api/trade/inquiries/{id}/background | 客户背调简报；**数据缺失维度以 `BACKGROUND_DATA_UNAVAILABLE` 标注** |
| POST | /api/trade/inquiries/{id}/reply-draft | 生成回复草稿（不发送） |
| POST | /api/trade/inquiries/{id}/send | 发送草稿{confirmed:true} → 未确认返回 `INQUIRY_REPLY_NOT_CONFIRMED` |
| POST | /api/trade/inquiries/{id}/archive | 归档（`spam` 默认归档**不删除**） |
| GET | /api/trade/inquiries/funnel | 五态漏斗（待处理 / 处理中 / 已报价 / 已成交 / 已流失） |

#### 订单跟单与客诉（FR-22）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET/POST | /api/trade/orders | 订单台账列表 / 创建 |
| GET/PATCH | /api/trade/orders/{id} | 详情 / 更新 |
| GET | /api/trade/orders/{id}/milestones | 里程碑时间线（10 个节点） |
| POST | /api/trade/orders/{id}/milestones/{key}/complete | 标记里程碑完成 |
| POST | /api/trade/orders/{id}/release | 放单 / 电放 —— **尾款未确认到账返回 `PAYMENT_NOT_RECEIVED_BLOCKED`（fail-closed）** |
| GET/POST | /api/trade/complaints | 客诉列表 / 登记 |
| GET/PATCH | /api/trade/complaints/{id} | 详情 / 更新状态 |
| POST | /api/trade/complaints/{id}/resolution | 生成处理方案草稿（补发/换货/退款/折让） |
| POST | /api/trade/complaints/{id}/close | 关闭并复盘 |
| GET | /api/trade/archive/{customer_id} | 客户归档（邮件/报价单/合同/单证/验货报告/收汇凭证，本地可检索） |

### 11.9 跨境电商全流程能力（开店 / 选品 / Listing / 客服 / 库存 / 财务）

> 对应 FR-K07~FR-K12，需求来源见 `docs/business-kuajing/跨境电商全流程能力蓝图.md`。
> 与 FR-20/FR-21 同源红线：**买家消息回复、Listing 提交均需人工确认**；**不实现**代采代发、刷单刷评、防关联技术手段（合规红线）。

#### 开店与合规（FR-K07）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET/POST | /api/kuajing/accounts | 店铺账号台账 / 创建{platform, site, region, status} |
| GET | /api/kuajing/accounts/{id}/compliance | 合规体检报告（认证/商标/VAT/资料一致性/防关联自查清单） |
| POST | /api/kuajing/accounts/{id}/compliance | 触发体检（异步，返回 job 状态） |

#### 选品与测款（FR-K08）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET/POST | /api/kuajing/candidates | 选品候选列表（四维评分）/ 新建候选 |
| GET | /api/kuajing/candidates/{id} | 详情（四维评分与依据、721 组合建议） |
| POST | /api/kuajing/candidates/{id}/test-plan | 生成测款方案（数量/预算/观察指标/**止损线与放量线**） |

#### 商品与 Listing（FR-K09）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET/POST | /api/kuajing/listings | Listing 草稿列表 / 创建并生成草稿 |
| GET | /api/kuajing/listings/{id} | 详情（含埋词检查与合规校验结果） |
| POST | /api/kuajing/listings/{id}/optimize | 链接优化诊断与改写建议 |
| POST | /api/kuajing/listings/{id}/submit | 提交上架 —— **命中合规校验时返回 `LISTING_COMPLIANCE_VIOLATION`，不自动提交** |

#### 客服与评价（FR-K10）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | /api/kuajing/messages | 买家消息列表（按平台分组） |
| POST | /api/kuajing/messages/{id}/reply-draft | 生成回复草稿（多语言，不发送） |
| POST | /api/kuajing/messages/{id}/send | 发送（`confirmed:true`；未确认拒绝） |
| GET | /api/kuajing/reviews | 评价列表（含差评维度归类） |
| GET | /api/kuajing/reviews/insights | VOC 洞察（高频痛点 Top N + 产品改进清单） |
| POST | /api/kuajing/reviews/solicit-plan | 索评时机建议（**不实现刷评/诱导好评**） |

#### 库存与补货（FR-K11）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | /api/kuajing/inventory | 库存看板（水位/库龄/动销） |
| GET/POST | /api/kuajing/restock-plans | 补货建议列表 / 生成建议 |
| POST | /api/kuajing/alerts/test | 触发断货与积压双预警测试 |
| GET/POST | /api/kuajing/returns | 退货台账 / 登记（含质检处置建议） |

#### 财务与复盘（FR-K12）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | /api/kuajing/settlements | 结算与对账（逐单/汇总两口径） |
| GET | /api/kuajing/profit | 利润核算（SKU 维度，**标注汇率与税率口径**） |
| GET | /api/kuajing/reports/daily | 日巡店摘要 |
| GET | /api/kuajing/reports/weekly | 周复盘（流量/转化/利润/库存四象限） |
| GET | /api/kuajing/reports/monthly | 月度经营报告 |

---

## 12. 审计与用量
### 12.1 审计日志

> 对应表 `audit_log`（`id, ts, actor, action, target, payload`）〔技术方案 §6.1〕。
> **审计不可删**；只记条数与摘要，不记密钥原文〔CONTRACT §5〕。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/audit-logs` | 审计查询（分页） |
| GET | `/api/audit-logs/{audit_id}` | 单条详情 |
| GET | `/api/audit-logs/export` | 导出 CSV（管理员） |

**查询参数**：

| 参数 | 说明 |
|---|---|
| `actor` | 操作者（用户 id / 实例标识 / `system`） |
| `action` | 动作名（见下表） |
| `target` | 目标（专家 id / 工具名 / 审批 pending_id 等） |
| `agent_id` | 关联专家 |
| `from` / `to` | 时间范围（ISO8601） |
| `page` / `page_size` | 分页 |

**`action` 取值（节选）**：

| action | 触发 |
|---|---|
| `auth.login` / `auth.logout` / `auth.as_user` | 登录 / 登出 / 身份代理 |
| `agent.create` / `agent.update` / `agent.delete` / `agent.publish` | 专家生命周期 |
| `tool.call` | 工具调用（记录 who / when / tool / args / result） |
| `tool.denied` | 工具被护栏或权限拒绝 |
| `approval.created` / `approval.decided` / `approval.expired` | 审批单全生命周期 |
| `security.policy_update` | 安全策略变更 |
| `channel.create` / `channel.test` / `channel.lease_reconcile` | 通道事件 |
| `cron.create` / `cron.run` / `cron.failed` | 定时任务事件 |
| `backup.create` / `backup.restore` | 备份事件 |
| `trade.doc_check` / `kuajing.follow` / `kuajing.plan` | 外贸与跨境垂直能力调用 |
| `secret.rotate` | 密钥轮换 |

**响应（200）**：

```json
{
  "items": [
    {
      "audit_id": "au-55c1",
      "ts": "2026-11-25T10:20:03+08:00",
      "actor": "u-8f2a1c",
      "action": "tool.denied",
      "target": "shell",
      "payload": { "reason": "命中危险命令规则 rule-001", "agent_id": "a-7c31d9", "command_summary": "rm -rf /…" }
    }
  ],
  "total": 512,
  "page": 1,
  "page_size": 20
}
```

| 情况 | HTTP | code |
|---|---|---|
| 普通用户查询他人审计 | 403 | `FORBIDDEN` |
| 查询参数非法 | 422 | `AUDIT_QUERY_INVALID` |

### 12.2 用量统计

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/usage` | 用量明细与汇总（见 §4.3） |
| GET | `/api/usage/summary` | 汇总视图：`{"items":[{"key":"2026-11-25","total_tokens":224490,"model_calls":312}],"total":224490}` |

### 12.3 安全策略读取与更新（管理员）

> 策略存 DB `settings` 表 `key='security_policy'`；护栏规则真源 `key='tool_guard.dangerous_shell_commands'`〔技术方案 §11.1；PRD FR-13〕。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/security/policy` | 读取 5 个分片策略 |
| PATCH | `/api/security/policy` | 更新策略（**默认 block，fail-closed**） |
| GET | `/api/security/tool-guard/rules` | 护栏规则列表 |
| PUT | `/api/security/tool-guard/rules` | 覆盖护栏规则集 |

**策略响应**：

```json
{
  "hitl":         { "enabled": true,  "mode": "require_approval", "categories": ["shell", "file_delete", "external_message"] },
  "filesystem":   { "enabled": true,  "mode": "block", "root_dir": "~/.waimaoban/agents/a-7c31d9" },
  "pii":          { "enabled": true,  "rules": ["phone", "id_card"] },
  "skill_scan":   { "enabled": true,  "mode": "block" },
  "tool_guard":   { "enabled": true,  "mode": "block" }
}
```

**护栏规则 schema**：

```yaml
- id: rule-001
  tools: ["shell"]
  params: ["command"]
  category: "destructive"
  severity: "critical"
  description: "递归强删"
  remediation: "改用文件工具的受控删除"
  patterns:
    - "(?i)rm\\s+-rf\\s+/"
  exclude_patterns: []
```

匹配方式：按 `tool + params` 定位 → 对参数值做正则匹配 → 命中 `patterns` 且不命中 `exclude_patterns` 即判定〔技术方案 §11.2〕。

| 项 | 约定 |
|---|---|
| 默认模式 | **`block`**（fail-closed）。Octop 的 `warn` 是缺陷，外贸伴不采用〔R-01；AC-07〕 |
| 三档模式 | `block`（拒绝 + 审计）/ `warn`（放行 + 审计）/ `require_approval`（转人工审批） |
| 配置无效 | **按最严格模式处理**（拒绝），不回退到 warn〔技术方案 §11.1；F-02〕 |
| 规则真源 | DB 唯一真源；磁盘缓存仅供查阅，不一致以 DB 为准并在启动时重建〔R-03〕 |
| 核心工具 | `ls` / `read_file` / `glob` / `grep` / `write_todos` / `task` **不可被禁用** |

| 情况 | HTTP | code |
|---|---|---|
| 非管理员 | 403 | `FORBIDDEN` |
| 策略结构非法 | 422 | `SECURITY_POLICY_INVALID`（**并按最严格模式生效**） |

---

## 13. 备份与运维

### 13.1 备份产物

| 项 | 约定 |
|---|---|
| 格式 | 单个 **`.tar.gz`**（**非 zip**）〔§13 `infra/backup/system_archive.py:52`〕 |
| 目录 | `~/.waimaoban/backups/`，命名 `waimaoban-backup-<UTC 时间戳>.tar.gz` |
| manifest | 顶层 **`manifest.json` 作为第一个 tar member**（便于只读探测内容）〔§13 `infra/backup/store.py:135`〕 |
| 内容 | `config/` + `db/waimaoban.db`（PG 为 `db/waimaoban.dump`）+ `workspaces/` + `skill-packages/` + `plugins/` + `knowledge/` |
| 跳过 | `.git` / `node_modules` / `.venv` / `dist` / `build` 等 |
| 一致性 | 迁移前自动 `wal_checkpoint(TRUNCATE)`〔技术方案 §7.3〕 |

**manifest 结构**：

```json
{
  "format_version": 2,
  "created_at": "2026-11-25T02:30:00Z",
  "app_version": "2.0.0",
  "includes": ["config", "db", "workspaces", "skill-packages", "plugins", "knowledge"],
  "db_kind": "sqlite",
  "entry_count": 1284,
  "checksums": { "db/waimaoban.db": "sha256:…" }
}
```

### 13.2 备份端点

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/backups` | 备份列表（分页）：`{"items":[{"name":"waimaoban-backup-20261125T023000Z.tar.gz","size_bytes":10485760,"created_at":"…","includes":["db","workspaces"]}],"total":3,"page":1,"page_size":20}` |
| POST | `/api/backups` | 创建备份（异步） |
| GET | `/api/backups/{backup_name}` | 备份详情（含 `manifest`） |
| GET | `/api/backups/{backup_name}/download` | 下载（**带一次性签名**，走 `/api/downloads` 豁免前缀） |
| DELETE | `/api/backups/{backup_name}` | 删除备份文件 |
| POST | `/api/backups/{backup_name}/restore` | 恢复 |

**创建请求**：

```json
{
  "include_chats": true,
  "include": ["config", "db", "workspaces", "skill-packages", "plugins", "knowledge"]
}
```

**创建响应（202）**：

```json
{ "name": "waimaoban-backup-20261125T023000Z.tar.gz", "status": "running", "created_at": "2026-11-25T02:30:00Z" }
```

| 情况 | HTTP | code |
|---|---|---|
| 已有备份任务在执行 | 409 | `BACKUP_IN_PROGRESS` |
| 非管理员 | 403 | `FORBIDDEN` |
| 备份文件不存在 | 404 | `BACKUP_NOT_FOUND` |
| 创建失败 | 500 | `BACKUP_CREATE_FAILED` |

### 13.3 恢复

**`POST /api/backups/{backup_name}/restore`**

请求：

```json
{
  "confirm": true,
  "owner_user_id": null,
  "force": false
}
```

**恢复语义（fail-closed）**：

| 规则 | 行为 |
|---|---|
| **默认不覆盖未备份内容** | manifest 读不出时**默认"不包含"**（保守），**不得**默认"全包含"〔坑 #10；R-09〕 |
| 显式确认 | 恢复必须带 `confirm: true`，否则 409 `BACKUP_RESTORE_CONFIRM_REQUIRED` |
| **恢复后强制轮换 JWT 密钥** | 恢复完成后**轮换** `secrets.k='jwt'`，**旧 token 立即失效**〔R-08；PRD FR-14；规避坑 #9〕 |
| 覆盖范围 | 仅恢复 manifest 中 `includes` 列出的部分；未列出的内容保持原样 |
| 恢复后热重建 | 恢复完成后调用 `reload_from_db()` 热重建调度与通道绑定，**无需重启进程**〔§9 `manager.py:113`〕 |
| 通道/定时任务 | 按租约状态决定"接管"还是"等待"〔PRD FR-16〕 |

**恢复响应（200）**：

```json
{
  "restored": true,
  "backup_name": "waimaoban-backup-20261125T023000Z.tar.gz",
  "restored_parts": ["config", "db", "workspaces"],
  "skipped_parts": ["plugins"],
  "jwt_secret_rotated": true,
  "report": "恢复完成，登录密钥已轮换，请重新登录。"
}
```

| 情况 | HTTP | code |
|---|---|---|
| manifest 不可读 | 500 | `BACKUP_MANIFEST_UNREADABLE`（**默认按"不包含"处理，不全量覆盖**） |
| 恢复过程失败 | 500 | `BACKUP_RESTORE_FAILED` |
| 未确认 | 409 | `BACKUP_RESTORE_CONFIRM_REQUIRED` |

### 13.4 健康检查与运维

| 方法 | 路径 | 鉴权 | 说明 |
|---|---|---|---|
| GET | `/api/health` | ❌ 豁免 | `{"status":"ok","version":"2.0.0","uptime_seconds":86400}` |
| GET | `/api/health/detailed` | 管理员 | 含 DB / 调度器 / 通道 / 租约 / 磁盘占用状态 |
| GET | `/api/version` | ❌ 豁免 | `{"version":"2.0.0","schema_version":8}` |
| POST | `/api/admin/rotate-secret` | 管理员 | 轮换密钥 `{"purpose":"jwt"}` → 旧密钥立即失效，写审计 |

> **迁移失败即中止启动**：单条迁移失败整体回滚该条并中止启动，**不**跳过继续〔F-16；技术方案 §7.3〕。

---

## 14. 错误码表

> **命名规范**〔技术方案 §18.2〕：全大写 + 下划线；资源在前、状态在后；安全类码必须能被前端识别为"需要人工介入"。
> **契约性质**：码一旦发布**不得改名、不得复用**〔CONTRACT §7.3.3〕。新增只能追加。
> **fail-closed 标记**：★ = 安全相关路径，**任何异常都按拒绝处理**，不得降级放行〔CONTRACT §4.3〕。

### 14.1 认证、用户与权限

| code | HTTP | 中文含义 | 触发场景 |
|---|---|---|---|
| `UNAUTHORIZED` | 401 | 未登录或登录状态已失效 | 请求未带 Bearer 令牌 |
| `TOKEN_INVALID` | 401 | 登录凭证无效，请重新登录 | JWT 签名错误 / 结构非法 |
| `TOKEN_EXPIRED` | 401 | 登录已过期，请重新登录 | JWT `exp` 已到期 |
| ★ `TOKEN_PURPOSE_INVALID` | 401 | 令牌用途不符，已拒绝 | `purpose` 缺失或非 `access`〔F-07〕 |
| ★ `TOKEN_VERSION_MISMATCH` | 401 | 登录状态已变更，请重新登录 | `password_version` / `mfa_version` 与库不一致〔F-08〕 |
| `FORBIDDEN` | 403 | 你没有权限访问该资源 | 越权访问他人资源 / 权限键不足 |
| `AS_USER_FORBIDDEN` | 403 | 只有管理员可以使用身份代理 | 普通用户调用 `/auth/as-user` |
| `USER_DISABLED` | 403 | 该账号已被停用 | `users.disabled = 1` |
| `LOGIN_FAILED` | 401 | 用户名或密码不正确 | 登录校验失败 |
| `LOGIN_LOCKED` | 429 | 登录失败次数过多，账号已临时锁定 | 连续失败 5 次，锁定 900 秒 |
| `PASSWORD_POLICY_VIOLATION` | 422 | 密码不符合安全策略 | < 8 位 / 缺字母或数字 / 命中 denylist / 等于旧密码 |
| `USER_NOT_FOUND` | 404 | 用户不存在 | 管理员操作用户 |
| `USERNAME_TAKEN` | 409 | 该用户名已被占用 | 创建用户重名 |
| `PERMISSION_KEY_UNREGISTERED` | 500 | 权限键未登记，已中止请求 | 引用了不在白名单的权限键〔F-09〕 |
| `PROFILE_REQUIRED` | 400 | 请先选择工作台 | 登录未传 `profile` 且无历史偏好〔FR-19〕 |
| `PROFILE_INVALID` | 400 | 工作台不存在，请重新选择 | `profile` 取值不在工作台清单内 |
| `PROFILE_NOT_INSTALLED` | 400 | 该工作台的行业能力包尚未安装，请先安装后使用 | 选了未安装的行业包（`installed=false`） |

### 14.2 专家

| code | HTTP | 中文含义 | 触发场景 |
|---|---|---|---|
| `AGENT_NOT_FOUND` | 404 | 专家不存在或已被删除 | 访问 / 操作已软删专家 |
| `AGENT_DISABLED` | 403 | 该专家已停用 | 停用专家仍从 Web / IM / cron 收消息 |
| `AGENT_MODEL_UNBOUND` | 422 | 该专家尚未绑定模型 | 未绑定模型即发起对话 |
| `AGENT_NAME_DUPLICATED` | 409 | 专家名称已存在 | 同 owner 下重名 |
| `AGENT_SHARED_READONLY` | 403 | 共享专家为只读副本，不能直接修改 | 改他人共享专家 |
| `AGENT_NOT_PUBLISHED` | 409 | 该专家尚未发布为共享专家 | 取消发布未发布专家 |
| `PUBLISHED_EXPERT_NOT_FOUND` | 404 | 共享专家不存在 | 访问共享专家库条目 |
| `PERSONA_TEMPLATE_NOT_FOUND` | 404 | 人设模板不存在 | 引用未知模板 |
| `WORKSPACE_PATH_INVALID` | 422 | 工作区路径不合法 | 非法工作区配置 |

### 14.3 模型与供应商

| code | HTTP | 中文含义 | 触发场景 |
|---|---|---|---|
| `PROVIDER_NOT_FOUND` | 404 | 模型服务商不存在 | 访问未知服务商 |
| `PROVIDER_NAME_DUPLICATED` | 409 | 该服务商名称已占用 | 登记重名 |
| `PROVIDER_IN_USE` | 409 | 该服务商正被专家绑定，无法删除 | 有专家绑定时删除 |
| `PROVIDER_KEY_INVALID` | 400 | 模型 API 密钥无效，请在 设置→模型 中检查 | 上游返回鉴权失败 |
| `PROVIDER_TEST_FAILED` | 502 | 模型服务商连通性测试失败 | 测试超时 / 网络不可达 |
| ★ `LLM_ERROR` | 502 | 模型调用失败，请稍后重试 | 上游模型失败且无可用备选〔F-20〕 |
| `LLM_RATE_LIMITED` | 429 | 上游模型服务限流，请稍后重试 | 上游 429 |
| `LLM_PROTOCOL_ERROR` | 502 | 模型返回内容格式不合法 | 响应结构不合约 |
| ★ `EMBEDDING_RESULT_INVALID` | 502 | 向量结果不完整，已整体失败 | embedding 缺项 / 重复 index〔F-12〕 |
| `MODEL_UNAVAILABLE` | 502 | 当前模型不可用，请先在 设置→模型 中绑定可用模型 | 专家绑定的模型被停用或删除 |

### 14.4 会话与聊天

| code | HTTP | 中文含义 | 触发场景 |
|---|---|---|---|
| `SESSION_NOT_FOUND` | 404 | 会话不存在 | 访问未知会话 |
| `SESSION_BUSY` | 409 | 该会话正在生成中，请先停止或等待完成 | 同一会话并发占用〔CONTRACT §2.10〕 |
| `THREAD_NOT_FOUND` | 404 | 会话线程不存在 | 访问未知 thread |
| `MESSAGE_NOT_FOUND` | 404 | 消息不存在 | 访问未知 message |
| `NO_ACTIVE_GENERATION` | 409 | 当前没有进行中的生成 | 停止生成时无活跃轮次 |
| `GENERATION_CANCELED` | 409 | 本轮生成已取消 | 用户主动停止 |
| `QUERY_REQUIRED` | 422 | 请提供查询关键词 | 搜索类端点 `q` 为空 |
| `PAGINATION_INVALID` | 422 | 分页参数无效 | `page < 1` 或 `page_size` 越界 |
| `VALIDATION_ERROR` | 422 | 请求参数不合法 | 字段级校验失败 |
| `SORT_FIELD_INVALID` | 422 | 排序字段不支持 | `sort` 不在端点允许列表 |

### 14.5 审批（HITL）

| code | HTTP | 中文含义 | 触发场景 |
|---|---|---|---|
| `APPROVAL_NOT_FOUND` | 404 | 审批单不存在 | 访问 / 恢复未知 pending_id |
| `APPROVAL_ALREADY_DECIDED` | 409 | 该审批单已被处理 | 重复决策 |
| `APPROVAL_DECISION_INVALID` | 400 | 审批决定不合法 | 决策类型非法 / `edit` 未给参数〔§6 `coordinator.py:226`〕 |
| ★ `APPROVAL_TIMEOUT` | 403 | 审批超时，已拒绝执行 | TTL 到期 → **按拒绝处理**〔F-03；AC-05〕 |
| ★ `APPROVAL_EXPIRED` | 403 | 审批单已过期，已拒绝执行 | 会话结束 / 生成取消 / **进程重启**〔F-04〕 |
| `APPROVAL_OWNER_MISMATCH` | 403 | 你不是该审批单的归属用户 | 他人决策 |
| `APPROVAL_ACTION_UNAVAILABLE` | 409 | 待审动作已失效，请重新发起 | 工具在审批期间被改动 |

### 14.6 工具与安全（fail-closed 重点）

| code | HTTP | 中文含义 | 触发场景 |
|---|---|---|---|
| ★ `TOOL_GUARD_BLOCKED` | 403 | 该命令已被安全护栏拦截，已拒绝执行 | 护栏 `block` 模式命中〔F-01〕 |
| ★ `TOOL_GUARD_CONFIG_INVALID` | 500 | 安全护栏配置无效，已拒绝全部命令 | 规则文件 / 配置解析失败〔F-02〕 |
| ★ `PATH_ESCAPE_BLOCKED` | 403 | 文件路径超出允许范围，已拒绝 | 路径越界 / 命中 denylist / 符号链接外跳〔F-06〕 |
| ★ `TOOL_NOT_FOUND` | 404 | 工具不存在或当前专家不可用 | 工具未注册 / 该专家不可用〔F-05〕 |
| `TOOL_DISABLED` | 403 | 该工具已被禁用 | 工具在目录中被停用 |
| `TOOL_ARGUMENT_INVALID` | 422 | 工具参数不合法 | 参数不满足 schema |
| `TOOL_EXECUTION_FAILED` | 500 | 工具执行失败 | 工具内部异常 |
| `TOOL_RETRY_EXHAUSTED` | 500 | 工具连续失败，已结束本轮 | 重试 5 次仍失败 |
| `TOOL_CONSECUTIVE_LIMIT` | 429 | 同一工具连续调用次数过多，已结束本轮 | 同名同参连击超 40 次 |
| ★ `PII_BLOCKED` | 403 | 内容命中隐私保护规则，已阻断 | PII 分片阻断 |
| ★ `CRON_HITL_UNSUPPORTED` | 403 | 定时任务场景不支持人工审批 | cron 运行命中审批门控〔F-10〕 |
| ★ `MCP_TOOL_NOT_ALLOWED` | 403 | 该工具不在允许清单内，已拒绝调用 | MCP 工具未在白名单 |
| ★ `CROSS_DISK_CONFIG` | 500 | 工作区与工具根目录必须位于同一磁盘 | Windows 跨盘配置〔F-19〕 |

### 14.7 记忆与技能

| code | HTTP | 中文含义 | 触发场景 |
|---|---|---|---|
| `MEMORY_NOT_FOUND` | 404 | 记忆不存在 | 删除 / 查未知记忆 |
| `MEMORY_IMPORT_INVALID` | 422 | 记忆导入格式不合法 | JSONL 解析失败 |
| `SKILL_NOT_FOUND` | 404 | 技能不存在 | 访问未知技能 |
| `SKILL_ALREADY_INSTALLED` | 409 | 该技能已安装 | 同 slug 重复安装 |
| ★ `SKILL_PACKAGE_INVALID` | 422 | 技能包未通过安全校验，已拒绝安装 | ZIP 六项校验任一不通过〔F-13〕 |
| ★ `SKILL_SCAN_BLOCKED` | 422 | 技能正文命中安全扫描规则，已拒绝安装 | 忽略指令 / 索取密钥 / 指向 secrets 目录〔F-14〕 |
| `SKILL_FRONTMATTER_INVALID` | 422 | 技能 frontmatter 不合法 | 缺 `name` / `description` |
| `SKILL_MARKET_UNAVAILABLE` | 502 | 技能市场暂不可用，请改用本地目录或 ZIP 安装 | 市场超时 / 响应异常 |
| `SKILL_MARKET_NOT_CONFIGURED` | 400 | 技能市场未配置，请改用本地目录或 ZIP 安装 | 未设置 `SKILL_MARKET_ORIGIN` |

### 14.8 知识库

| code | HTTP | 中文含义 | 触发场景 |
|---|---|---|---|
| `KB_NOT_FOUND` | 404 | 知识库不存在 | 访问未知知识库 |
| `KB_NAME_DUPLICATED` | 409 | 该知识库名称已存在 | 同 owner 下重名 |
| `KB_SHARED_READONLY` | 403 | 共享知识库为只读，不能修改 | 改他人共享库 |
| `KB_DOCUMENT_NOT_FOUND` | 404 | 知识库文档不存在 | 访问未知文档 |
| `KB_DOCUMENT_DUPLICATED` | 409 | 同路径文档已存在 | 重复上传同路径 |
| `KB_DOCUMENT_NOT_READY` | 409 | 文档尚未摄取完成 | 检索未就绪文档 |
| `KB_UNSUPPORTED_FORMAT` | 415 | 不支持该文档格式 | 非白名单后缀 |
| `KB_K_INVALID` | 422 | 检索条数 k 必须在 1 到 20 之间 | `k` 越界 |
| `KB_SEARCH_FAILED` | 500 | 知识库检索失败，请稍后重试 | 检索内部异常 |

### 14.9 通道

| code | HTTP | 中文含义 | 触发场景 |
|---|---|---|---|
| `CHANNEL_NOT_FOUND` | 404 | 通道不存在 | 访问未知通道 |
| `CHANNEL_NOT_CONNECTED` | 409 | 通道尚未连接，请先启用并等待连接成功 | 测试发送时状态非 `connected` |
| `CHANNEL_CREDENTIAL_INVALID` | 403 | 通道凭据无效，请重新填写 | Token 失效 / 凭据错误 |
| `CHANNEL_RATE_LIMITED` | 429 | 通道发送超出速率限制，请稍后再试 | 单 chat 1 req/s / 单用户 60s 10 条 |
| ★ `CHANNEL_DRIVER_NOT_REGISTERED` | 409 | 该通道驱动未注册，暂不接入外网 | 未注册类型保持 `configuring`〔F-18〕 |
| `CHANNEL_LEASE_CONFLICT` | 409 | 通道已被其它实例接管 | 租约抢占失败 |
| `CHANNEL_TEST_FAILED` | 502 | 通道测试发送失败 | 出站失败 |

### 14.10 定时任务

| code | HTTP | 中文含义 | 触发场景 |
|---|---|---|---|
| `CRON_NOT_FOUND` | 404 | 定时任务不存在 | 访问未知任务 |
| `CRON_TRIGGER_INVALID` | 422 | 定时触发条件不合法 | trigger 语法错 / `interval` 秒数 ≤ 0 |
| `CRON_NATURAL_PARSE_FAILED` | 422 | 无法把这句话解析成定时规则 | 自然语言解析失败 |
| ★ `CRON_REQUIRES_INTERACTION` | 422 | 定时任务不能等待人工审批，请调整任务描述 | 提示词暗示需要确认 / 绑定 `require_approval` 工具 |
| `CRON_ALREADY_RUNNING` | 409 | 任务已在其它实例运行 | 落结果时租约 token 不符 |
| `CRON_LEASE_LOST` | 409 | 执行租约已失效，本次执行已取消 | 续租失败 |
| `CRON_TIMEOUT` | 504 | 定时任务执行超时，已终止 | 超过 300 秒 |

### 14.11 连接器与 MCP

| code | HTTP | 中文含义 | 触发场景 |
|---|---|---|---|
| `CONNECTOR_NOT_FOUND` | 404 | 连接器不存在 | 访问未知连接器 |
| `CONNECTOR_TEST_FAILED` | 502 | 连接器连通性测试失败 | 出站失败 |
| ★ `DECRYPT_FAILED` | 500 | 凭据无法解密，请重新授权 | Fernet `InvalidToken`；**不回退明文、不打印密文**〔F-15；AC-12〕 |
| `CREDENTIAL_EXPIRED` | 401 | 连接器凭据已过期，请重新授权 | `credential_expires_at` 已过 |
| `OAUTH_STATE_INVALID` | 400 | 授权状态校验失败或已被使用，请重新发起授权 | `state` 非法 / 重复使用 |
| `OAUTH_CALLBACK_FAILED` | 400 | 授权回调处理失败 | `code` 换 token 失败 |
| `MCP_SERVER_NOT_FOUND` | 404 | MCP 服务不存在 | 访问未知 server |
| `MCP_DISCOVERY_FAILED` | 502 | MCP 工具发现失败 | 连接或 list_tools 失败 |
| `MCP_TRANSPORT_INVALID` | 422 | MCP 传输方式不合法 | `transport` 不在 `stdio` / `http` |
| `CHANNEL_ERROR` | 400 | 通道不可用，请检查通道配置 | 通道层通用故障（未分类） |

### 14.12 外贸与跨境垂直能力

| code | HTTP | 中文含义 | 触发场景 |
|---|---|---|---|
| `TRADE_DOCS_REQUIRED` | 422 | 请提供要勾稽的单证 | 提交单证审核但未带文档 |
| `TRADE_DOC_KIND_MISSING` | 422 | 请在文件名中标明单证类型，例如 invoice-测试.txt | 无法识别单证类型 |
| `TRADE_CHECK_NOT_FOUND` | 404 | 单证审核结果不存在 | 查询未知 check_id |
| `QUOTE_FLOOR_MISSING` | 422 | 没有找到报价底线，请在资料中写明「报价底线：数字」 | 报价越线判定但无底线 |
| `FX_MONITOR_NOT_FOUND` | 404 | 汇率监控配置不存在 | 访问未知监控项 |
| `FX_PAIR_INVALID` | 422 | 币对格式不正确，应形如 USD/CNY | 币对格式错 |
| `RADAR_CARD_NOT_FOUND` | 404 | 跟踪卡不存在 | 访问未知跟踪卡 |
| `RADAR_DIMENSION_MISSING` | 200 | 该维度数据缺失（结果内标注，不报错） | 数据源不可用；**禁止编造**〔NFR-K3〕 |
| ★ `KUAJING_REFUSED` | 422 | 该请求涉及商标 / 专利 / 版权侵权风险，已拒绝 | 仿冒品牌请求〔NFR-K1〕 |
| `VIDEO_PROVIDER_NOT_CONFIGURED` | 400 | 未配置视频生成服务，请先在 设置→模型 中填写密钥 | Provider 缺 Key〔AC-K4〕 |
| `SITE_INSPECT_FAILED` | 502 | 站点巡检失败，请稍后重试 | 站点不可达且非本地故障 |
| `DEVMAIL_PLACEHOLDER_MISSING` | 422 | 开发信还有未填写的占位符，请先补全后再发送 | 占位符未填充〔FR-20〕 |
| `DEVMAIL_RISK_PHRASE_DETECTED` | 200 | 文案含高退信风险措辞（结果内提示，不阻断） | 命中风险词检查 |
| `DEVMAIL_SEQUENCE_NOT_FOUND` | 404 | 开发信序列不存在 | 访问未知序列 |
| `DEVMAIL_CONTACT_DUPLICATED` | 409 | 该联系人已在其它进行中的序列中，已跳过重复发送 | 跨序列去重〔FR-20〕 |
| `INQUIRY_NOT_FOUND` | 404 | 询盘不存在 | 访问未知询盘 |
| `INQUIRY_ALREADY_HANDLED` | 409 | 该询盘已处理，请勿重复操作 | 重复响应/建档 |
| `INQUIRY_REPLY_NOT_CONFIRMED` | 422 | 回复尚未人工确认，不能发送 | 未确认外发〔FR-21〕 |
| `BACKGROUND_DATA_UNAVAILABLE` | 200 | 该维度数据缺失（简报内标注，不报错） | 背调数据源不可用；**禁止编造**〔FR-21〕 |
| `ORDER_NOT_FOUND` | 404 | 订单不存在 | 访问未知订单 |
| `ORDER_MILESTONE_INVALID` | 422 | 该订单当前状态不允许此操作 | 里程碑状态机越级 |
| ★ `PAYMENT_NOT_RECEIVED_BLOCKED` | 422 | 尾款尚未确认到账，不能放单或电放 | **fail-closed 货权红线**〔FR-22〕 |
| `COMPLAINT_NOT_FOUND` | 404 | 客诉记录不存在 | 访问未知客诉 |
| `COMPLAINT_STATE_INVALID` | 422 | 当前客诉状态不允许此操作 | 客诉闭环状态机越级 |
| `KUANJIING_DATA_UNAVAILABLE` | 200 | 该维度数据缺失（结果内标注，不报错） | 平台数据源不可用；**禁止编造**〔NFR-K3〕 |
| `LISTING_COMPLIANCE_VIOLATION` | 422 | Listing 存在合规问题，请先修改后再提交 | 命中违规词/品牌词/埋词不足；**不自动提交** |
| `LISTING_KEYWORD_MISSING` | 422 | 核心关键词未正确埋入标题，请调整 | 埋词检查未通过 |
| `REVIEW_NOT_FOUND` | 404 | 评价记录不存在 | 访问未知评价 |
| `RESTOCK_PLAN_NOT_FOUND` | 404 | 补货建议不存在 | 访问未知补货计划 |
| `SETTLEMENT_MISMATCH` | 422 | 结算金额与订单明细对不平，请核对 | 对账差异超阈值 |
| `PROFIT_CALC_MISSING_COST` | 422 | 缺少成本项，无法计算利润 | 缺采购价/头程/佣金等；**不得给出"利润为正"结论** |
| `STORE_ACCOUNT_NOT_FOUND` | 404 | 店铺账号不存在 | 访问未知店铺 |
| `BUYER_MESSAGE_NOT_FOUND` | 404 | 买家消息不存在 | 访问未知消息 |
| `KUANJIING_POLICY_REFUSED` | 422 | 该请求涉及违规操作，已拒绝 | 代采代发/刷单刷评/防关联技术手段等请求〔合规红线〕 |

### 14.13 备份与系统

| code | HTTP | 中文含义 | 触发场景 |
|---|---|---|---|
 `BACKUP_NOT_FOUND` | 404 | 备份文件不存在 | 访问未知备份 |
| `BACKUP_CREATE_FAILED` | 500 | 备份创建失败 | 打包异常 |
| `BACKUP_IN_PROGRESS` | 409 | 已有备份任务在执行中 | 并发创建 |
| `BACKUP_RESTORE_CONFIRM_REQUIRED` | 409 | 恢复备份需要显式确认 | 未带 `confirm: true` |
| ★ `BACKUP_MANIFEST_UNREADABLE` | 500 | 备份清单无法读取，已按保守策略不覆盖未备份内容 | manifest 损坏〔R-09；坑 #10〕 |
| `BACKUP_RESTORE_FAILED` | 500 | 备份恢复失败 | 恢复过程异常 |
| `CONFIG_ERROR` | 400 | 配置缺失或无效 | 配置项非法 / 服务未就绪 |
| `STORAGE_ERROR` | 500 | 存储层错误，请稍后重试 | 控制面库故障 |
| `INTERNAL_ERROR` | 500 | 服务内部错误，请稍后重试 | 未分类异常兜底 |
| ★ `MIGRATION_FAILED` | 500 | 数据库迁移失败，已中止启动 | 迁移脚本执行失败〔F-16〕 |
| `PAYLOAD_TOO_LARGE` | 413 | 内容超出大小限制 | 上传超限 |
| `AUDIT_QUERY_INVALID` | 422 | 审计查询参数不合法 | 时间范围倒置 / 未知 `action` |
| `SECURITY_POLICY_INVALID` | 422 | 安全策略结构不合法，已按最严格模式生效 | 分片或护栏规则结构非法〔F-02〕 |
| `FILE_NOT_FOUND` | 404 | 文件不存在 | 工作区文件操作 |
| `RATE_LIMITED` | 429 | 请求过于频繁，请稍后再试 | 通用限流 |
| `NOT_READY` | 503 | 服务尚未就绪，请稍后再试 | 数据库 / 运行时未装载 |

---

## 15. 附录

### 15.1 错误码与 HTTP 状态速查

| HTTP | 语义 | 代表错误码 |
|---|---|---|
| **400** | 语义参数非法 / 凭据问题 | `CONFIG_ERROR` `PROVIDER_KEY_INVALID` `APPROVAL_DECISION_INVALID` `OAUTH_STATE_INVALID` `OAUTH_CALLBACK_FAILED` `MCP_TRANSPORT_INVALID` `KUAJING_REFUSED` `VIDEO_PROVIDER_NOT_CONFIGURED` `SKILL_MARKET_NOT_CONFIGURED` |
| **401** | 未登录 / 令牌无效 | `UNAUTHORIZED` `TOKEN_INVALID` `TOKEN_EXPIRED` `TOKEN_PURPOSE_INVALID` `TOKEN_VERSION_MISMATCH` `LOGIN_FAILED` `CREDENTIAL_EXPIRED` |
| **403** | 无权限 / 安全拒绝 | `FORBIDDEN` `AS_USER_FORBIDDEN` `USER_DISABLED` `AGENT_DISABLED` `AGENT_SHARED_READONLY` `APPROVAL_TIMEOUT` `APPROVAL_EXPIRED` `APPROVAL_OWNER_MISMATCH` `TOOL_GUARD_BLOCKED` `PATH_ESCAPE_BLOCKED` `TOOL_DISABLED` `PII_BLOCKED` `MCP_TOOL_NOT_ALLOWED` `KB_SHARED_READONLY` `CHANNEL_CREDENTIAL_INVALID` `CRON_HITL_UNSUPPORTED` |
| **404** | 不存在 | `USER_NOT_FOUND` `AGENT_NOT_FOUND` `PUBLISHED_EXPERT_NOT_FOUND` `PERSONA_TEMPLATE_NOT_FOUND` `PROVIDER_NOT_FOUND` `SESSION_NOT_FOUND` `THREAD_NOT_FOUND` `MESSAGE_NOT_FOUND` `APPROVAL_NOT_FOUND` `MEMORY_NOT_FOUND` `SKILL_NOT_FOUND` `KB_NOT_FOUND` `KB_DOCUMENT_NOT_FOUND` `CHANNEL_NOT_FOUND` `CRON_NOT_FOUND` `CONNECTOR_NOT_FOUND` `MCP_SERVER_NOT_FOUND` `RADAR_CARD_NOT_FOUND` `TRADE_CHECK_NOT_FOUND` `FX_MONITOR_NOT_FOUND` `BACKUP_NOT_FOUND` `FILE_NOT_FOUND` |
| **409** | 状态冲突 | `USERNAME_TAKEN` `AGENT_NAME_DUPLICATED` `AGENT_NOT_PUBLISHED` `PROVIDER_NAME_DUPLICATED` `PROVIDER_IN_USE` `SESSION_BUSY` `NO_ACTIVE_GENERATION` `GENERATION_CANCELED` `APPROVAL_ALREADY_DECIDED` `APPROVAL_ACTION_UNAVAILABLE` `SKILL_ALREADY_INSTALLED` `KB_NAME_DUPLICATED` `KB_DOCUMENT_DUPLICATED` `KB_DOCUMENT_NOT_READY` `CHANNEL_NOT_CONNECTED` `CHANNEL_DRIVER_NOT_REGISTERED` `CHANNEL_LEASE_CONFLICT` `CRON_ALREADY_RUNNING` `CRON_LEASE_LOST` `BACKUP_IN_PROGRESS` `BACKUP_RESTORE_CONFIRM_REQUIRED` |
| **413** | 载荷过大 | `PAYLOAD_TOO_LARGE` |
| **415** | 格式不支持 | `KB_UNSUPPORTED_FORMAT` |
| **422** | 校验失败 / 策略无效 | `VALIDATION_ERROR` `PAGINATION_INVALID` `SORT_FIELD_INVALID` `QUERY_REQUIRED` `PASSWORD_POLICY_VIOLATION` `AGENT_MODEL_UNBOUND` `MEMORY_IMPORT_INVALID` `SKILL_PACKAGE_INVALID` `SKILL_SCAN_BLOCKED` `SKILL_FRONTMATTER_INVALID` `KB_K_INVALID` `CRON_TRIGGER_INVALID` `CRON_NATURAL_PARSE_FAILED` `CRON_REQUIRES_INTERACTION` `TRADE_DOCS_REQUIRED` `TRADE_DOC_KIND_MISSING` `QUOTE_FLOOR_MISSING` `FX_PAIR_INVALID` |
| **429** | 限流 / 锁定 | `LOGIN_LOCKED` `LLM_RATE_LIMITED` `CHANNEL_RATE_LIMITED` `RATE_LIMITED` `TOOL_CONSECUTIVE_LIMIT` |
| **500** | 服务端错误 | `INTERNAL_ERROR` `STORAGE_ERROR` `DECRYPT_FAILED` `TOOL_GUARD_CONFIG_INVALID` `TOOL_EXECUTION_FAILED` `TOOL_RETRY_EXHAUSTED` `BACKUP_CREATE_FAILED` `BACKUP_RESTORE_FAILED` `BACKUP_MANIFEST_UNREADABLE` `CROSS_DISK_CONFIG` `MIGRATION_FAILED` `PERMISSION_KEY_UNREGISTERED` `KB_SEARCH_FAILED` |
| **502** | 上游错误 | `LLM_ERROR` `LLM_PROTOCOL_ERROR` `EMBEDDING_RESULT_INVALID` `PROVIDER_TEST_FAILED` `MODEL_UNAVAILABLE` `SKILL_MARKET_UNAVAILABLE` `CONNECTOR_TEST_FAILED` `MCP_DISCOVERY_FAILED` `CHANNEL_TEST_FAILED` `SITE_INSPECT_FAILED` |
| **503** | 未就绪 | `NOT_READY` |
| **504** | 超时 | `CRON_TIMEOUT` |

**WS 关闭码速查**（**禁止改码**〔CONTRACT §7.3.2〕）：

| 码 | 含义 | 客户端动作 |
|---|---|---|
| **4001** | 鉴权失败（token 无效 / 过期 / purpose 不符） | 重新登录后重连 |
| **4003** | 越权（不是该专家的 owner，无权访问） | 停止重连，提示无权限 |
| **1011** | 服务端错误 / 运行时未就绪 | 指数退避重试 |

### 15.2 变更记录：v1 → v2

| # | 变更项 | v1 | v2 | 依据 |
|---|---|---|---|---|
| 1 | **聊天主通道** | `POST /api/sessions/{id}/chat`（SSE 全量流式） | **`WS /api/agents/{agent_id}/chat/ws?token=<jwt>`**（WS 主通道）；SSE 只剩 2 处辅助 | 实证 §4；PRD 决策 D8；AC-08 |
| 2 | **错误封套** | `{"code","message"}` | **`{"error":{"code","message","details"}}`** | 实证 §4 `infra/errors.py:397`；CONTRACT §4.2；坑 #19 |
| 3 | **错误 code 命名** | 小写下划线（`not_found` / `config_error`） | **大写下划线资源优先**（`AGENT_NOT_FOUND` / `CONFIG_ERROR`） | 技术方案 §18.2 |
| 4 | **错误文案** | 中文 | 中文，**且按 `Accept-Language` 本地化**（内置 zh-CN，其余回退） | 实证 §4；技术方案 §18.4 |
| 5 | **审批单持久化** | 内存 / 进程内 | **落库 `approvals` 表**（重启不丢） | PRD D9；坑 #18；AC-10 |
| 6 | **审批 pending_id** | 短字符串（`token_hex(2)` 语义，16 bit） | **UUID4** | 实证 §6 `:111`；技术方案 §11.3 |
| 7 | **审批状态** | `pending/approved/denied` | **`pending/approved/rejected/expired`**（四态） | 实证 §6 `:11`；CONTRACT §3.4 |
| 8 | **审批决策类型** | approve / deny | **`approve` / `edit` / `reject` / `respond`** | 实证 §6 `infra/agent_mcp/protocol.py:68` |
| 9 | **审批恢复** | 无 | `POST /api/agents/{agent_id}/chat/hitl/resume`（SSE） | 实证 §6 `api/routers/chat/routes.py:227` |
| 10 | **轨迹事件** | 无 | `trajectory_events` 表 + `GET …/trajectory/stream`（`after_seq` / `Last-Event-ID` 续传） | 实证 §2 / §4；AC-08 |
| 11 | **密码哈希** | bcrypt | **Argon2id**（≥8 位含字母数字、14 条 denylist、不等于旧密码） | 实证 §3；PRD FR-06 |
| 12 | **JWT 密钥位置** | 文件（`secrets/`） | **DB `secrets` 表 `k='jwt'`**（首次 `os.urandom(32)`） | 实证 §3；坑 #1；PRD FR-06 |
| 13 | **JWT `purpose`** | 无 | **必填**（access / mfa / reauth），缺失即拒（fail-closed） | 实证 §3；CONTRACT F-07 |
| 14 | **token 版本号** | 无 | `password_version` / `mfa_version` → **改密码即全量失效** | 实证 §3 `api/deps.py:141-156`；PRD FR-06 |
| 15 | **滑动续期响应头** | 无 | **`X-Waimaoban-Access-Token`**（剩余寿命 < 2/3 TTL 时下发） | 技术方案 §9.2 |
| 16 | **登录锁定** | 无 | **5 次 / 900 秒 → HTTP 429**（不是 423） | 实证 §3；坑 #20；PRD FR-06 |
| 17 | **显式刷新端点** | 无 | `POST /api/auth/refresh` | PRD FR-06 |
| 18 | **登出端点** | 无 | `POST /api/auth/logout` | PRD FR-06 |
| 19 | **资源命名** | `/experts` `/models` `/kb` | **`/agents` `/providers` `/knowledge-bases`**（与 v2 canonical 表名对齐） | 技术方案 §6.1 / §6.2 |
| 20 | **长期记忆存储** | 控制面 `memories` 表 | **Layer 3 独立记忆库**（PG 下每专家 schema），控制面**不建** `memories` 表 | 技术方案 §3；PRD FR-05 |
| 21 | **定时任务路径** | `/cron` | **`/cron-jobs`**（表 `cron_jobs`），新增 `trigger` / `task_type` / 租约字段 | 技术方案 §6.1 / §6.2 |
| 22 | **定时任务触发语法** | `expr`（5 段 cron） | **`trigger`**：`interval:<秒>` / `cron:<Unix 5 字段，0=周日>` / `date:<ISO>`；自然语言创建返回解析结果待确认 | 实证 §9；技术方案 §13.2 |
| 23 | **租约机制** | 无 | cron `run_lease_owner/token/until`；channel `runtime_lease_owner/token/until` + `runtime_generation`；**90/30/25** 三常量 | 实证 §5 / §9；PRD FR-16；AC-09 |
| 24 | **租约字段可见性** | — | owner / until / generation **可见**；**token 永不回显** | 技术方案 §12.4 |
| 25 | **连接器** | 无独立连接器模型 | `connectors` 表 + **Fernet 凭据入库** + `status` / `credential_expires_at` | PRD FR-10 / FR-18 |
| 26 | **解密失败** | 兼容明文回退 | **硬失败**（`DECRYPT_FAILED`），不回退明文、不打印密文 | 实证 §10 `fernet.py:73-80`；坑 #15；AC-12 |
| 27 | **OAuth** | 无 | `state` **一次性消费** + **PKCE** + token 自动刷新 + 失效标 `reauth_required` | PRD FR-18 |
| 28 | **技能 frontmatter** | 自定义 | **`name` / `description` / `metadata.octop.*` + 顶层 `removed`**（YAML 解析） | 实证 §7；PRD FR-08 |
| 29 | **技能安装安全** | 仅路径 + 5 MiB | **六项校验**：条目数 ≤ 2000 / 总量 ≤ 64 MiB / 压缩比 > 100 / 符号链接 / 加密条目 / 路径逃逸 | 实证 §7；技术方案 §10.4；R-04 |
| 30 | **技能市场** | 无 | `/api/skill-market/search` + `/showcase`；**默认关闭**，未配置只给本地目录 / ZIP 两个入口 | 实证 §7；技术方案 §15.3；NFR-04 |
| 31 | **知识库检索方式** | 自动注入上下文 | **默认工具触发式**（`search_knowledge`，`k` ∈ 1..20），可选自动注入开关 | 实证 §1 / §8；PRD FR-09 |
| 32 | **知识库引用** | 弱 | **必须带来源编号**（`来源[1] 采购合同.pdf 第12段`）；未命中必须明说"知识库中没有相关内容" | AC-04；CONTRACT F-17 |
| 33 | **护栏默认值** | 默认 block（v1 语义） | **默认 `block` 且 fail-closed**（Octop 的 `warn` 不采纳）；配置无效按最严格处理 | 实证 §10；坑 #2；AC-07 |
| 34 | **安全分片** | 单一策略 | **5 分片**：`hitl` / `filesystem` / `pii` / `skill_scan` / `tool_guard`，权限键 `security_*` | 实证 §10；PRD FR-13 |
| 35 | **PII 脱敏** | 只存不执行 | **出网前执行**（默认手机号 + 身份证），审计只记条数不记原文 | 实证 §10；坑 #4；PRD FR-13 |
| 36 | **cron × HITL** | 未说明 | **明确禁止**：命中审批门控一律拒绝并写审计 | 实证 §9；PRD FR-12；CONTRACT F-10 |
| 37 | **cron 列表可见性** | 管理员可见全部 | **仅 owner 可见，管理员也返回空** | 实证 §2；PRD FR-17；AC-11 |
| 38 | **共享与用户组** | 仅 `shared` 布尔位 | **`published_experts` + `user_group` / `user_group_member` / `resource_group_grant` + `as_user` 代理** | 实证 §2；PRD FR-17 |
| 39 | **隔离实现** | 手写 `WHERE user_id` | **`ScopedRepo` 包装器**（构造期绑定 owner） | PRD D10；技术方案 §6.4 |
| 40 | **备份格式** | zip | **单个 `.tar.gz`**，顶层 `manifest.json` 为**第一个 tar member** | 实证 §13；PRD FR-14 |
| 41 | **恢复语义** | 全量覆盖 | **默认不覆盖未备份内容**；manifest 读不出 → 默认"不包含" | 坑 #10；PRD FR-14；R-09 |
| 42 | **恢复后密钥** | 保留旧 JWT secret | **强制轮换 JWT 密钥**，旧 token 立即失效 | 坑 #9；PRD FR-14；R-08；AC-12 |
| 43 | **工具白名单** | 无限 | **MCP 工具默认全部拒绝**，须显式加白名单；审批会话工具数上限 64 | 实证 §1 / §8；PRD FR-10 |
| 44 | **外贸垂直端点** | `/trade/*`（散落） | 归入 §3.6：**单证审核提交/结果查询、报价助手、汇率监控配置、贸易知识库命中查询、HS 编码、Incoterms** | PRD FR-15 |
| 45 | **跨境行业包端点** | `/kuajing/*`（部分） | 归入 §3.6.5 / §3.6.6：**爆款雷达跟踪卡 + 四维周报 + 爆款预测评分 + 作战方案包 + 合规跟款 + 脚本 / 样片 / 评论 / SEO / 站点巡检** | FR-K01~FR-K06 |
| 46 | **合规红线** | 部分 | **明确 fail-closed**：仿冒品牌请求直接拒绝并给替代建议；用户 prompt 不可覆盖 | NFR-K1；AC-K2 |
| 47 | **数据源降级** | 未标注 | 维度缺失必须显式标注，**禁止编造数据** | NFR-K3；AC-K1 |
| 48 | **路径前缀统一** | 混用 `/experts` `/models` `/kb` | **统一 `/api`**，无第二个前缀 | 本次重写目标 |

### 15.3 与其它文档的对应关系

| 本文章节 | 对应文档 |
|---|---|
| §1 通用约定 | `CONTRACT.md` §4.2 / §4.4；`技术方案.md` §18 |
| §2 认证与用户 | `技术方案.md` §9；`PRD.md` FR-06 / FR-17 / FR-18 |
| §3 专家 | `技术方案.md` §5 / §6 / §10；`PRD.md` FR-03 / FR-15 |
| §3.6 外贸与跨境 | `PRD.md` FR-15；`docs/business-kuajing/行业包能力规格-爆款全链路.md` FR-K01~FR-K06 |
| §4 供应商 | `技术方案.md` §1 / §9.5；`PRD.md` FR-02 / FR-18 |
| §5 会话与聊天 | `技术方案.md` §4 / §5 / §17；`PRD.md` FR-04；`CONTRACT.md` §7.3 |
| §6 审批 | `技术方案.md` §11.3；`CONTRACT.md` §3.4；`PRD.md` FR-13 |
| §7 记忆与技能 | `技术方案.md` §3 / §15；`PRD.md` FR-05 / FR-08 |
| §8 知识库 | `技术方案.md` §14；`PRD.md` FR-09 |
| §9 通道 | `技术方案.md` §16；`PRD.md` FR-11 |
| §10 定时任务 | `技术方案.md` §12 / §13；`PRD.md` FR-12 / FR-16 |
| §11 连接器与 MCP | `技术方案.md` §9.5 / §10；`PRD.md` FR-10 / FR-18 |
| §12 审计与用量 | `技术方案.md` §6.1 / §11；`PRD.md` FR-13 |
| §13 备份与运维 | `技术方案.md` §7.3 / §19；`PRD.md` FR-14；实证 §13 |
| §14 错误码表 | `CONTRACT.md` §4.1 / §4.3；`技术方案.md` §18.2 / §18.3 |

> **本文与实现同源**：新增 / 修改端点时，同 PR 内更新本文与前端消费代码〔CONTRACT §7.4〕。
