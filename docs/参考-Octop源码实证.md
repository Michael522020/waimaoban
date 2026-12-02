# 参考：Octop v1.0.3b7 源码实证研究笔记

> 研究日期：2026-11-25 | 源码位置：`C:\Users\94765\WorkBuddy\2026-11-17-14-38-22\octop-src`（来自官方 zip）
> 研究方式：4 个并行子代理定向研读源码，结论均带 `路径:符号` 证据
> **本篇的用途**：外贸伴 v2 文档集的技术基线。v1 文档集是基于 README/公开资料的推断，v2 全部以本篇实证为准。

## 0. 最重要的发现：Octop 的核心是外部 PyPI 包

```
pyproject.toml:24-27,40
  octop-harness >= 1.0.11   ← Agent 运行时（LangGraph/deepagents 图循环）
  octop-memory  >= 1.0.5    ← 记忆系统
  octop-gateway >= 1.0.4    ← IM 通道传输层
  octop-browser             ← CDP 浏览器自动化
```

**仓库内不含**：LangGraph 工具循环本体、system prompt 最终拼接顺序、记忆召回算法、通道基类、SecurityPolicy 定义、护栏正则匹配引擎、PII 脱敏实现。

### 对外贸伴的三条决策影响

| 决策 | 变化 | 理由 |
|---|---|---|
| **不做 LangGraph 依赖** | ✅ 维持 | 外贸伴自研轻量 Agent 循环，**把安全逻辑（护栏/PII/审批）自研入库**，不外置成 pip 依赖——Octop 把核心安全放到外部包，导致安全行为随依赖版本漂移，且无法本地审计 |
| **不用 Octop 的运行时** | ✅ 维持 | MIT 协议允许参考，但直接依赖会把架构绑死在 harness 的 API 上；自研可控 |
| **通道层做成可插拔适配器** | 🆕 新增 | 照抄 Octop 的插件通道机制：微信等非官方协议独立 adapter，主仓库零改动 |

## 1. Agent 运行时

| 角色 | 实际类 | 职责 |
|---|---|---|
| AgentRuntime | `infra/agents/manager.py:515 AgentManager` | 全局注册表（进程唯一），持 agent row → HarnessAgent 映射 |
| HarnessAgent | 外部包 | LangGraph 智能体本体 |
| Processor | `infra/gateway/process/processor.py:172 GlobalProcessor` | 消息路由 + slash 分发 + chunk 投影 |

- 创建链：`:684 boot()` → `:4226 _agent_runtime_bundle()` → `:4450 _build_harness_config()` → `:4767 HarnessAgentConfig` → `:3843 acreate_agent()`。
- 复用：`:1360 _octop_harness_or_none()`；销毁：`:1368 stop()` / `:1272 delete()` / `:2240 reload()`。
- 并发锁：`:1341 _lifecycle_lock_for(agent_id)`（agent 级）、`:1348 _thread_execution_lock(agent_id, thread_id)`（线程级串行）。
- **主扩展点**：`_build_harness_config()` 一个函数汇总全部注入（tools / middleware / mcp / skills / memory / system prompt）——新人第一份该读的文件，外贸伴照此结构设计 `build_agent_config()`。

### 上下文组装（Octop 侧只供给参数，拼接在外部包内）

| 内容 | 来源 |
|---|---|
| system prompt | `agents.system_prompt` 列；人设由 `persona/loader.py:56 PersonaLoader.render()` 生成，`:3068 apply_persona_mbti()` |
| SOUL.md 等人格文件 | `workspace/dir.py:498 system_files_path_from_config()` → 默认 `.octop/`；含 `SOUL.md / IDENTITY.md / USER.md / MEMORY.md / AGENTS.md` |
| 近期对话窗口 | 来自 harness checkpoint（thread_id），窗口大小未确认 |
| 长期记忆 | 传 `memory` 元组 + `memory_recall_inject_enabled` 开关（`manager.py:276`） |
| **知识库** | **非自动注入**——模型主动调 `search_knowledge` 工具（`knowledge/tools.py:98`），描述按轮动态改写（`knowledge/hint.py:94`）；未绑定 KB 时工具被移除 |
| 技能说明 | `manager.py:4709-4721 skill_dirs` = 配置技能 + 技能包目录 |

**Token 预算**：`settings/runtime_limits.py:200` `CONFIGURABLE_MAX_INPUT_TOKENS`（默认上限 128000，`:48`）；自动压缩 `settings/compaction.py:24-27`——trigger 0.85 / keep 0.10 / trim 8000 token。

### 工具调用循环

- 上限：`runtime_limits.py:195,290` `max_iters` → LangGraph `recursion_limit`；`ConsecutiveToolCallMiddleware(limit=tool_call_run_limit)` 默认 **40**（`:49,158,170`），`middleware/consecutive_tool_call.py:39` 在 `after_model` 检测同名同参连击，超限注入 error ToolMessage 并 `jump_to="end"`。
- 错误：`ToolRetryMiddleware(max_retries=5, on_failure="continue")`（`runtime_limits.py:183-191`）；`SafeModelFailoverMiddleware`（`manager.py:4832`）。
- HITL：`hitl_required` chunk → `processor.py:1441` 注册 → `manager.py:2168 resume_hitl()`；工具白名单上限 64（`security/hitl_session.py:21`）。

## 2. 数据层

### 连接与方言
- `infra/db/pool.py` `DatabasePool` 是 **Protocol**（非基类）：`dialect` + `connect()` / `transaction()` / `close()`。
- 实现 `SqlitePool`（单连接 + RLock，`:33`）、`PostgresPool`（psycopg_pool，min=1/max=8，`:180`）；选择点 `infra/db/factory.py:34`。
- **占位符策略**：仓库层统一写 `?`，`PostgresPool` 边界用 `qmark_to_pyformat()` 改写为 `%s`（`pool.py:15,136`）。
- SQLite PRAGMA（`pool.py:48`）：`foreign_keys=ON` / `journal_mode=WAL` / Windows 下 `synchronous=NORMAL`；事务用 **`BEGIN IMMEDIATE`**（`:84`）避免多 worker `SQLITE_BUSY_SNAPSHOT`。

### 迁移机制
- 目录 `infra/db/migrations/`，命名 `NNN_description.sql`（SQLite）与 `NNN_description.pg.sql`（PG）**成对**；当前 001–025。
- 版本跟踪：单表 `_schema_version(version)`，每份迁移末尾自增。
- SQLite 分支额外跑 24 个 `_ensure_*_schema()` 幂等修复助手（因为 `ALTER TABLE ADD COLUMN` 无 `IF NOT EXISTS`，`migrate.py:2494-2523`）。
- 触发：启动 `run_migrations`；热切换 DB 时 `infra/db/rebind.py:119` 再跑。

### 关键表（字段名英文原文）

| 表 | 关键字段 |
|---|---|
| `users` | `id, username(UNIQUE), password_hash, role, display_name, disabled, locale, login_failed_count, login_locked_until, preferences_json, email, sso_provider_id, permissions, role_name, avatar_icon, mfa_version, password_version, last_login_at` |
| `agents` | `id, agent_id(UNIQUE), user_id→users(id), name, description, persona_mbti, default_model, system_prompt, enabled, config_json, last_state, last_error, icon, template_name, is_shared, kind(expert/team), color, skill_package_ids, published_expert_id, welcome_message, knowledge_base_ids, mcp_servers` |
| `sessions` | `id, session_key(UNIQUE), agent_id→agents(agent_id), user_id, channel_type, chat_type, thread_id, unread_count, channel_id, channel_subject_id, channel_metadata` |
| `threads` | `id, thread_id(UNIQUE), agent_id, user_id, title, pinned, last_active, artifacts, model_ref, conversation_mode, contributed, hitl_policy` |
| `thread_messages` | `id, thread_id, seq, message_id, role, message_json, created_at`；`UNIQUE(thread_id,seq)` |
| `thread_history_projection` | `thread_id(PK), status, updated_at, error` |
| `trajectory_events` | `id, event_id(UNIQUE), agent_id, thread_id, seq, ts, kind, turn_id, is_error, summary, payload_json` |
| `channels` | `id, channel_id(UNIQUE), agent_id, user_id, kind, name, config_json, enabled, runtime_lease_owner/token/until, runtime_generation`；`UNIQUE(agent_id,name)` |
| `cron_jobs` | `id, cron_id(UNIQUE), agent_id, user_id, name, trigger, prompt, session_key, fresh_thread, model, task_type(text/agent), mcp_servers, enabled, last_run_at, last_status, last_error, run_lease_owner/token/until` |
| `providers` | `id, name(UNIQUE), kind, base_url, api_key, extra_json, models_json, enabled` |
| `connectors` | `id, instance_id(UNIQUE), user_id, kind, display_name, status, shared, mcp_server_name, credential_blob(BLOB), credential_expires_at, config_json` |
| `knowledge_bases` | `id, knowledge_base_id(UNIQUE), owner_user_id→users(id), name, description, default_open, shared, embedding_model, embedding_dim, doc_count`；`UNIQUE(owner_user_id,name)` |
| `knowledge_documents` | `id, document_id(UNIQUE), kb_id, path, filename, is_dir, content_type, byte_size, content_hash, status, error_message, chunk_count`；`UNIQUE(kb_id,path)` |
| `skill_packages` | `id, skill_package_id(UNIQUE), name(UNIQUE), description, skill_count, icon_name/url` |
| `usage_log` | `id, ts, agent_id, user_id, thread_id, model, input_tokens, output_tokens, total_tokens, source, cache_read_tokens, reasoning_tokens, model_calls` |
| `audit_log` | `id, ts, actor, action, target, payload` |
| `secrets` | `k(PK), v(BLOB), created_at, rotated_at` |
| `settings` | `key(PK), value` |
| `user_role` / `user_group` / `user_group_member` / `resource_group_grant` | 角色与用户组权限模型 |
| `trajectory_events` | 轨迹审计流（可按 `after_seq` 续传） |

### 三层存储架构（ADR-002）——**最重要的设计决策**

| 层 | 位置 | 内容 |
|---|---|---|
| Layer 1 控制面 | SQLite / PostgreSQL | 用户、专家配置、会话索引、连接器、cron |
| Layer 2 harness 持久层 | `{workspace}/checkpoints.sqlite` | 对话 checkpoint（消息正文） |
| Layer 3 agent 记忆 | SQLite: `{workspace}/.octop/memory.sqlite`；PG: 同 DSN + schema `agent_<id>` | 长期记忆 |

**`memories` / `skills` / `approvals` 三张表在 Octop 中不存在**：
- 记忆在 Layer 3 独立库；
- 技能是文件系统（`{workspace}/skills/<slug>/SKILL.md`），`skill_packages` 只存元数据；
- HITL pending 在**进程内存**（`gateway/hitl/store.py:68 HitlPendingStore`，TTL 1800s）→ **重启丢失**。

### 权限模型：三层
1. **SQL 层**：repo 方法手写 `WHERE user_id = ?`（`repos/agents.py:192`、`repos/knowledge.py:188`）——无统一拦截层。
2. **API 层共享助手**：`api/common/agent.py` — `user_owns_agent(:14)` / `assert_agent_owner(:18)` / `_user_may_access(:26)` / `require_agent_row(:45)` / `assert_agent_access(:112)`；共享资源 + 用户组可见性 `expert_visible_to()`。
3. **中间件层**：`api/middleware/jwt_auth.py:38` 只做认证，不做资源级 owner 校验。
- 管理员：`user.is_admin` 短路放行（`infra/users/identity.py:28`）；`as_user` 代理仅管理员可用（`api/common/agent.py:57`）。
- cron 列表**仅 owner**，admin 也返回空（`docs/api.md:287`）。

## 3. 鉴权

| 项 | 实现 |
|---|---|
| JWT | HS256；`infra/auth/tokens.py:30 sign_token(secret, *, sub, uname, role, purpose, ttl_seconds=86400, mfa_version, password_version, amr, jti)`；`purpose` 必填（access/mfa/reauth）**fail-closed**（`:11-17,44`） |
| 密钥位置 | **DB `secrets` 表 key='jwt'**（`api/deps.py:116`；`infra/server.py:856 _ensure_jwt_secret()` 首次 `os.urandom(32)`）——⚠️ 文档说在 `~/.octop/secrets/jwt_secret`，实际不存在该目录 |
| 轮换 | `SecretRepo.rotate("jwt", os.urandom(32))`（`cli/commands/admin.py:121`）→ 立即失效全部 token |
| 滑动续期 | 剩余寿命 < 2/3 TTL 时下发 `X-Octop-Access-Token` 响应头（`api/deps.py:35,160`） |
| 版本失效 | token 内 `mfa_version`/`password_version` 必须等于 DB 当前值（`api/deps.py:141-156`）→ 改密码即全量失效 |
| 密码哈希 | **Argon2id**（`infra/users/password.py:10 argon2.PasswordHasher()`）；策略 `validate_password_policy`：≥8 位、含字母+数字、14 个常见口令 denylist、不等于旧密码（`:12,48`） |
| 登录锁定 | `login_max_attempts`(5) + `login_locked_until`(900s) → HTTP **429**（`infra/errors.py:200`；⚠️ `docs/api.md:740` 写 423，不一致） |
| 权限键 | `infra/users/permissions.py:56 PERMISSIONS` 约 50 个键，`_p(key, category, zh, en, ...)`；`require_permission(key)` 依赖工厂，key 不在白名单**立即 RuntimeError**（防拼写错误静默放权，`api/deps.py:226`） |
| 依赖注入 | `api/deps.py`：`get_server(:85)` / `require_database(:92)` / `current_user(:211)` / `require_permission(:226)` / `require_any_permission(:247)` / `require_admin(:265)` |
| 豁免路径 | `_JWT_EXEMPT_PREFIXES`（setup/health/i18n/oauth-callback/internal-mcp/downloads）+ 22 条精确路径（`api/deps.py:40-74`） |

## 4. API 层

### App 工厂与中间件顺序（`api/app.py:build_app`）

```python
app.add_middleware(CORSMiddleware, ...)
install_bridge_proxy(app, server)   # 最内层
install_jwt_auth(app, server)
install_setup_lockdown(app, server)
```
Starlette 中**最后添加的最先执行** → 实际序：`setup_lockdown` → `jwt_auth` → `bridge_proxy` → 路由（`app.py:143-144` 注释确认）。

### 路由组织
- 目录 `api/routers/`，约 70 个模块 + 子包（browser/chat/desktop/mobile）。
- 统一挂载助手 `_RouterMount` dataclass + `_mount_routers(app, mounts)`（`app.py:81`）。
- 注册顺序按业务域：setup → auth → preferences/i18n/health → users → agents → chat → connectors → bridge → knowledge → internal_mcp → channels → cloud → cron → settings → envs → search → providers → voice → admin → storage_backends → filesystem → mbti → experts → teams → managed → text_assist → workspace → agent_files → memory → proactive-care → usage → skill_packages → skills → subagents → terminal → uploads → update → browser → desktop → plugins。
- 双 Router 模式：同一模块导出 `router` / `admin_router`，分别挂 `/api/xxx` 与 `/api/admin/xxx`。

### 响应约定
- 成功：无强制 envelope，直接 dict 或 Pydantic 模型；删除返 204；流式返 `StreamingResponse`/`WebSocket`。
- 错误：**统一 envelope**（`infra/errors.py:397`）：
  ```json
  { "error": { "code": "AGENT_NOT_FOUND", "message": "...", "details": {} } }
  ```
  `code` 取自 `ErrorCode(StrEnum)`（约 180 个码，`errors.py:13`）；`status` 由 `_DEFAULT_STATUS` 映射（`:185`）；`message` 按 `Accept-Language` 本地化（`OctopError.to_envelope(locale=...)`）。
- ⚠️ 少数端点裸抛 `HTTPException(400, detail=...)`（`chat/routes.py`）→ 产生 `{"detail": ...}` 而非统一 envelope。**外贸伴必须避免此不一致**。
- ⚠️ JWT 中间件直接 return JSONResponse，**绕过** exception handler，故自己也要构造 envelope（`jwt_auth.py:64`）。

### 流式：WebSocket 为主 + SSE 为辅（**与 v1 文档的重要差异**）

| 通道 | 端点 | 用途 |
|---|---|---|
| **WebSocket** | `WS /api/agents/{agent_id}/chat/ws?token=<jwt>` | **聊天主通道**（`api/routers/chat/ws.py:54`） |
| SSE | `POST /api/agents/{id}/chat/hitl/resume` | HITL 审批恢复（一次性续跑） |
| SSE | `GET /api/agents/{id}/threads/{thread_id}/trajectory/stream` | 轨迹事件流，支持 `after_seq` / `Last-Event-ID` 续传 |

- WS 鉴权走 **query 参数**（token 放 URL）；失败 `close(4001)`，越权 `close(4003)`，未就绪 `close(1011)`。
- WS 客户端→服务端：`user_turn` / `ping` / `subscribe` / `cancel` / `steer_remove`。
- WS 服务端→客户端：`pong` / `turn.started` / `turn.resumed` / `turn.ended` / `steer.ack` / `steer.queued` / `steer.drained` / `steer.discarded` / `steer.removed` / `steer.rejected` / `steer.queue_snapshot` / `error` / `done`。
- SSE 帧格式（`api/routers/chat/sse.py:24`）：`event: chunk\ndata: {json}\n\n`；终止帧 `{"type":"done"}` / `{"type":"error"}` / `{"type":"done","hitl_paused":true}`。

## 5. 通道层

### 关键结构：BaseChannel 在外部包
`octop_gateway.channel.BaseChannel` / `octop_gateway.manager.ChannelManager` / `octop_gateway.models.InboundMessage` / `octop_gateway.constraints.ChannelConstraints`。

仓库内两个参考实现：`infra/gateway/ws/ws_channel.py:42 WebSocketChannel`、`infra/gateway/cli/cli_channel.py:33 CliChannel`。

必须覆写的方法（由两实现反推）：

| 方法 | 职责 |
|---|---|
| `__init__(processor, *, channel_id, debounce_seconds)` | 注入 MessageProcessor |
| `channel_type` | 类属性 |
| `_default_constraints() -> ChannelConstraints` | `show_thinking` / `show_tool_hints` / `send_rate_limit` |
| `async start()` / `async stop()` | 连接生命周期 |
| `parse_inbound(raw) -> InboundMessage` | **平台事件 → 内部结构** |
| `get_debounce_key(msg) -> str` | 消息聚合键 |
| `should_batch_inbound(msg) -> bool` | 是否合并消息 |
| `async _send_text(subject, text)` | 出站文本 |
| `async _send_content(subject, parts)` | 出站多模态 |
| `async _send_media(subject, media)` | 出站媒体 |

### 消息归一化
`InboundMessage` 字段：`channel_id, channel_type, channel_session_id, channel_subject(ChannelSubject: subject_id/display_name/chat_type/metadata/first_seen/last_seen), content(list[ContentPart]: TextContent/ImageContent/VideoContent/AudioContent/FileContent), tenant_id, timestamp, text, metadata`。

**会话键** `infra/gateway/process/message_keys.py:158 session_key_from_message(msg, agent_id)`：优先 `metadata["session_key"]`；Telegram topic 隔离为三段 `channel_id/chat_id/topic_id`（`quote(safe="")` 转义，`:164-176`）；否则 `ThreadRegistry.make_key(agent_id, channel_type, subject_id, chat_type)`。

**用户身份映射** `message_keys.py:112 resolve_user_id_for_message(msg, agent_owner_id)`：IM 的 subject_id 是平台身份域，**不等于** users.id，需显式映射。

### 通道级租约（防多实例重复消费）
`infra/db/lease.py`：`LEASE_SECONDS=90` / `RENEW_SECONDS=30` / `RECONCILE_SECONDS=25`；`gateway.py:837 _safe_register_channel()` claim 租约；`gateway.py:804 reconcile_channels()` 每 25s±5s 对账。

### 新增微信类通道的推荐路径（不走主仓库）
```
插件 setup(ctx): ctx.channel(kind, ChannelClass, label=..., fields=...)
   ↓
宿主: infra/gateway/plugin_channels.py:75 apply_plugin_channels()
   ↓
octop_gateway.channels.register_channel_kind(kind, cls, plugin_id=...)
```
约束：类必须继承 `BaseChannel`；**不保证插件自身的消息幂等与权限策略**（`docs/plugin-channels.md:5,11`）。

### Telegram 值得抄的设计
- `channels/telegram_bridge.py:102 TelegramBridge`；`:170 _send_choices()` 把 pending 渲染成原生按钮；`:221 send_buttons(subject, text, actions, ttl=1800)`；`:290 _action()` 回调构造 `_ButtonReply` 并 `channel.enqueue()`；`:340 _button_reject_reason()` 点击后**二次校验**——拒绝原因枚举：`owner_changed` / `thread_rebound` / `model_unavailable` / `pending_expired_or_resolved` / `question_index_changed` / `user_mismatch`；群聊放宽 thread 严格校验（`strict_thread = not msg.metadata.get("is_group")`）。
- 限流：单 chat 1 req/s，宿主侧刻意**不先发 typing**（否则拖慢提示本身，`:243-244`）。

### 微信线索
`infra/gateway/channels/qr_bind.py:102 weixin_qr_generate()` → 外部包 `octop_gateway.channels.weixin.login_qr.WeixinQRLogin`；`context_token` 机制（`infra/utils/weixin_context.py:13-56`，主动推送会剥离，需持久化到 session metadata `db/repos/sessions.py:187 remember_weixin_context_token`）。

## 6. HITL（人工审批）

| 项 | 实现 |
|---|---|
| 存储 | **内存** `infra/gateway/hitl/store.py:68 HitlPendingStore._records: dict[str, HitlPendingRecord]` |
| TTL | `_DEFAULT_TTL_SECONDS = 1800`（`:13`）；惰性 GC `_gc()`（`:334`），超 TTL 置 `status="expired"` |
| pending_id | `secrets.token_hex(2)`（**仅 16 bit**，`:111`） |
| 状态机 | `pending` / `approved` / `rejected` / `expired`（`:11`） |
| Record 字段 | `pending_id, thread_id, agent_id, user_id, session_key, channel_type, action_requests, review_configs, created_at, status, ask_question_index, ask_answers, resume_agent_id, resume_thread_id`（`:48`） |
| 槽位唯一 | `_same_pause_slot`（`:16`）= session_key + thread_id + resume_agent_id；同动作幂等 `_actions_equivalent`（JSON 规范化比较，`:38`） |
| 协调器 | `infra/gateway/hitl/coordinator.py:261 HitlChannelCoordinator`；`:289 register_from_request()`；`:274 owned_tool_approval()` |
| 卡片解析 | `infra/gateway/hitl/format.py:23 normalize_hitl_request()`（解 LangGraph Interrupt 信封，最多 3 层 `value` 嵌套）；`:56 parse_action_requests()` → `{name, args, description}`；`:87 extract_questions()`；`ASK_USER_TOOL_NAME = "ask_user_question"`（`:14`） |
| 决策类型 | `approve` / `edit` / `reject` / `respond`（`infra/agent_mcp/protocol.py:68`） |
| Dashboard 恢复 | `POST /api/agents/{agent_id}/chat/hitl/resume`（SSE）→ `api/routers/chat/routes.py:227 resume_hitl`；body `HitlResumeBody{thread_id, pending_id, decisions}`；pending 不存在 → SSE error + `hitl.expired`；决策不合法 → 400（`coordinator.py:226`） |
| IM 恢复 | `coordinator.py:584 iter_utterance_resolution` / `:551 iter_slash_resolution` / `:620 _iter_approval_decision` |
| 会话级自动批准 | `coordinator.py:150 iter_with_session_auto_approve(max_rounds=8)`；**命令护栏永不自动批准**（`_TOOL_GUARD_MARKERS`，`:80`） |
| 前端感知 | `api/routers/chat/history.py:512 pending_hitl_payload` → `{pending_id, action_requests, review_configs}`；`:248 hitl_store.pending_thread_ids(agent_id, user_id)` 标记 awaiting |
| 策略持久化 | `infra/agents/security/hitl_session.py HitlSessionPolicyStore`（**策略落库 threads.hitl_policy，pending 不落库**） |

## 7. 技能系统

| 项 | 实现 |
|---|---|
| frontmatter 解析 | `infra/utils/frontmatter.py:78 parse_frontmatter(text) -> (meta, body)`；去 BOM（`:12`）；frontmatter **不必在首行**（允许前置空行/HTML 注释，`:23`）；YAML 解析失败 → 视为无 frontmatter |
| 字段 | `name`、`description`、`metadata.octop.{emoji, icon_url, label{zh,en}, summary{zh,en}, source, display_name, requires}`、顶层 `removed` |
| 落地路径 | `skills/<slug>/SKILL.md`（`infra/skills/skill_packages.py:33`）；内置 `_builtin_skills/<slug>/SKILL.md`（`infra/agents/manager.py:3643`） |
| 安装 | `infra/skills/install.py:29 SkillInstallTarget` Protocol（`skill_exists`/`write_files`/`after_install`）；`:142 commit_skill_install()`；`:157 install_skill_from_url`；`:175 install_skill_from_skillhub`；`:88 prepare_skillhub_package` |
| 包规范化 | `infra/skills/skill_packages.py:103 resolve_skill_package` → `:68 normalize_skill_files`：必须含根 SKILL.md 且 UTF-8；`MAX_SKILL_FILES=2000`；`MAX_SKILL_BYTES=64MiB`；路径禁空/`\x00`/反斜杠/绝对路径/`..`/Windows 盘符（`:51`）；slug 禁空/`.`开头/`/`/`\`（`:38`）；目录读取禁符号链接（`:141`） |
| ZIP 安全 | `infra/skills/skillhub_market.py:202 _validate_zip`：条目 ≤2000；解压总量 ≤64MiB；拒符号链接与非普通文件（`:216`）；拒加密条目（`flag_bits & 0x1`，`:220`）；拒压缩炸弹（成员 >1MiB 且压缩比 >100，`:229`）；路径安全 `_safe_zip_path`（`:185`） |
| 市场协议 | `docs/skill-market.md`：`GET {SKILL_MARKET_ORIGIN}/api/v1/search`、`/api/v1/showcase/{hot,featured,newest,recommended,trending,paid}`、`/api/v1/download?slug=`；超时 10s/30s；JSON ≤4MiB；ZIP ≤32MiB；UA `octop-skillhub-market/1.0` |
| 注入 prompt | **在外部包** `octop_harness.skills.catalog`；仓库内仅 `infra/agents/manager.py:3568 list_skill_summaries` |
| 工具注册 | **技能本身不注册工具**；工具来自 harness 内置 + 插件 `ctx.tool()` + 连接器/MCP |

## 8. 知识库 RAG

| 项 | 实现 |
|---|---|
| 摄取格式 | `infra/knowledge/parse.py:32 parse_document(path, *, ocr=None)`：纯文本后缀集（`:18`）/`json`/`html`/`csv`/`tsv`；`.pdf`(pymupdf `:49`)/`.docx`(`:56`)/`.wps`,`.doc`(`:58`)/`.pptx`(`:65`)/`.xlsx`,`.xlsm`(openpyxl `:74`)/`.xls`(xlrd `:76`)；图片走 OCR（`infra/knowledge/ocr.py`）；编码 utf-8-sig → gb18030（`:81`） |
| 分块 | `infra/knowledge/chunk.py:6 chunk_text(text, *, size=800, overlap=120)` — **固定字符窗口**，非语义非 token |
| Embedding | `infra/knowledge/embed.py:17 embed_knowledge_texts(services, texts)`；backend 由 settings `knowledge_embedding_backend`：**onnx（默认，本地）** vs remote；remote 走 `POST {base_url}/embeddings`，batch ≤20（`_KNOWLEDGE_EMBEDDING_BATCH_LIMIT`），按 `data[].index` 重排并校验重复/缺失 |
| 向量存储（SQLite） | `infra/knowledge/index.py:26 KnowledgeIndex` → `{knowledge_dir}/{kb_id}/index.sqlite`；表 `chunks(chunk_id PK, doc_id, ordinal, text, embedding BLOB, meta_json)`；BLOB = `struct.pack("<Nf")` float32；**进程内余弦**（`:146`） |
| 向量存储（PG） | `infra/knowledge/pg_index.py:25 PgVectorKnowledgeIndex` → 表 `public.knowledge_chunks`（常量 `infra/db/file_store.py:25`）；列 kb_id/chunk_id/doc_id/ordinal/text/embedding vector/meta_json JSONB；PK(kb_id,chunk_id)；索引 `idx_knowledge_chunks_doc`；需 `CREATE EXTENSION vector` |
| 检索 | `infra/knowledge/retrieve.py:34 retrieve_context()` → `:70 _retrieve_context_sync`；默认 `DEFAULT_RETRIEVAL_K=8`、`DEFAULT_CONTEXT_CHAR_BUDGET=6000`（`:25-26`）；权限：admin → `list_all()`，否则 `list_visible(user_id)`（`:89-93`）；仅 `status=="ready"` 且非目录（`:110-114`）；打分 pgvector `1 - (embedding <=> q)`（`pg_index.py:184`）/ SQLite 进程内余弦；排序 `ranked.sort(key=score, reverse=True)`（`:128`）；可选 rerank（`infra/knowledge/rerank.py`，失败回落向量序 `:181`）；图谱扩展占 k//4 槽位（`infra/knowledge/graph.py`） |
| 工具 | `infra/knowledge/tools.py:98 build_knowledge_tools(services)` → `StructuredTool(name="search_knowledge")`；签名 `search_knowledge(query: str, k: int = 8) -> str`，k ∈ [1,20]（`:101-119`）；上下文取自 LangGraph `get_config()["configurable"]`（`user`/`user_is_admin`/`knowledge_base_ids`/`locale`，`:56`）；返回纯字符串；无 KB → "No knowledge bases selected for this turn."；无命中 → "No relevant passages found."；异常 → "Knowledge search failed: {exc}"；description 动态注入 KB 列表（`:36`，每条截断 240 字符） |

## 9. 定时任务

| 项 | 实现 |
|---|---|
| 调度器 | APScheduler `AsyncIOScheduler`（`infra/cron/manager.py:88`）；管理器 `CronManager`（`:71`）；默认时区 `Asia/Shanghai`（`:80`） |
| Trigger 语法 | `infra/cron/trigger.py:77 build_trigger(spec, *, timezone)`：`interval:<秒>`（必须>0，`:103`）/`cron:<Unix 5 字段>`（`_unix_day_of_week`，0=Sun，`:34`）/`date:<ISO>`/`agently:<instance_id>`（外部事件，`:27`） |
| misfire | 周期任务 60s 宽限；一次性任务 24h（`trigger.py:17-19`）；一次性判定 `one_shot_disposition`（`:119`）→ schedule/close/miss |
| 持久化 | `db/repos/cron.py:137 CronJobRepo`；表 `cron_jobs` |
| 防丢 | `cron/manager.py:103 boot()` → `:138 reconcile_user_jobs()` 从 DB 重建；`:113 reload_from_db()` 热重建（备份恢复后用，不重启）；`:162 _reconcile_loop()` 每 25s+rand(0,5) 对账 |
| **租约（防重复执行）** | `db/repos/cron.py:219 claim_run(cron_id, owner, lease_seconds, force)` 条件 UPDATE（仅当 `run_lease_until IS NULL OR < now`）；`:244 renew_run_lease` / `:256 finish_run` / `:277 release_run_lease`；常量 `db/lease.py` 90s/30s；`cron/manager.py:347 _run_user_job` claim 失败即跳过；`:373 _execute_claimed` 后台 `_renew()` 续租，**丢租约则取消执行**；`cron/job.py:79` 落结果时校验 token，不符抛 `CRON_ALREADY_RUNNING` |
| 路由 | `infra/cron/delivery.py:52 CronDeliveryService.deliver()` → `gateway.run_in_session(agent_id, session_key, _locked)` **会话锁内执行**；`fresh_thread` → `thread_registry.reset_by_session_key()`；pinned → `_bind_pinned_thread()`；否则 `_bind_latest_thread()`；task_type `text`(`:97`) / `agent`(`:141`) |
| **cron × HITL** | `_deliver_agent` 遇 `hitl_required` 直接 `raise RuntimeError("cron agent run requires user interaction")`（`:173-176`）——**定时任务场景不支持人工审批** |
| Agent 工具 | `infra/cron/tools.py:132 build_cronjob_tools(cron_manager)` → `cronjob_list/get/create/update/delete/run_now` |

## 10. 安全机制

| 机制 | 实现 |
|---|---|
| 全局策略 | `infra/agents/security/policy_store.py:15 SecuritySettingsStore`；存 DB `settings` key=`security_policy`；**定义在外部包 `octop_harness.security.models.SecurityPolicy`** |
| **默认策略** | `policy_store.py:18 _default_policy()`：`hitl.enabled=False`、`tool_guard={"enabled":True,"mode":"warn"}` → **开箱只告警不拦截**（⚠️ 这是 Octop 的默认值，外贸伴必须改为 block） |
| 策略分片 | `api/routers/security.py:20-33`：5 片 `hitl`/`filesystem`/`pii`/`skill_scan`/`tool_guard`，各自权限键 `security_*` |
| 护栏规则 | 文件 `~/.octop/security/tool_guard/dangerous_shell_commands.yaml`（`infra/utils/paths.py:104`）；**真源在 DB** key=`tool_guard.dangerous_shell_commands`；`tool_guard_rules.py:42 ensure_seeded()` DB→磁盘缓存 |
| 规则 schema | `api/routers/security.py:111-121`：`id / tools / params / category / severity / description / remediation / patterns / exclude_patterns` → 按 tool+params 定位，正则匹配 + 排除项 |
| 匹配引擎 | **外部包** `octop_harness.security.tool_guard.rule_guardian`；模式 `block\|warn\|require_approval` |
| 工具禁用 | `infra/agents/settings/tool_catalog.py`：`CRITICAL_TOOLS={ls,read_file,glob,grep,write_todos,task}` 不可禁 |
| 容器沙箱 | `infra/backend/docker_spec.py`：`sandbox_scope=agent\|user\|fixed`、`sandbox_prefix=octop_sandbox`；透传 allow_network/memory/cpus/pids_limit/command_timeout/auto_remove/volumes |
| **OS 级隔离** | `infra/utils/bwrap.py:159 ensure_bubblewrap()` 自动装 apt/dnf/yum/pacman/zypper；**只有 Linux+bwrap 才是真 OS jail**（`infra/utils/host_dirs.py:102 host_jail_enforced()`）；其它平台只约束工具路径，不约束进程权限——代码注释明确要求"UI 不得称其为 sandbox" |
| 路径穿越 | `infra/utils/host_dirs.py:191 assert_safe_host_path()`：`os.path.realpath` + `startswith` 包含判定（刻意用 CodeQL 可识别模式）；denylist `_DENIED_PREFIXES_POSIX=("/proc","/sys","/dev","/etc","/root")`（`:24`） |
| grep 补丁 | `infra/backend/grep_safety.py`：跳 `/proc,/sys,/dev`（伪文件无限输出致 OOM，issue #2101）；ripgrep 输出强制 UTF-8（Win cp936 崩，#1959）——**运行时 monkey-patch，升级易静默失效** |
| 加密 | `infra/crypto/fernet.py`：**Fernet**（AES-128-CBC+HMAC-SHA256），**按用途分钥** `connector/bridge/sso/storage/provider/voice/settings/mfa_fernet`；密钥存 DB `secrets` 表；`WeakKeyDictionary` 缓存 |
| 密文仓储 | `infra/crypto/sealed_repos.py`：`SealedProviderRepo`/`SealedVoiceProviderRepo`/`SealedBackendRepo` 装饰器 |
| ⚠️ 解密失败 | `fernet.py:73-80 open_text()` catch `InvalidToken` → **静默返回存储值（密文当明文）**；legacy 明文永久兼容 |

## 11. 配置

优先级：**env > config.json > 代码默认**（`src/octop/config.py:load_config`）。
- `~/.octop/config.json`（`OCTOP_HOME` 可改根目录）；`~/.octop/env` 是 dotenv，**在 config.json 之前**应用。
- 另有 DB `settings` 表（键值配置）与 `secrets` 表（敏感值）两类运行时存储配置。
- `infra/app_config.py` 读写 config.json 时**不丢未知键**（`save_structured_config` 合并写 + `write_json_atomic` 原子写）；`_display_config` **剥离** `database.password`（返回 `has_database_password` 布尔）。
- `OctopConfig` 主要字段（`config.py:127`）：`bind_host(127.0.0.1)` / `port(8088)` / `log_level` / `access_token_ttl_seconds(86400)` / `login_max_attempts(5)` / `login_lockout_seconds(900)` / `cors_origins([])` / `default_timezone(Asia/Shanghai)` / `enable_dashboard(True)` / `enable_api_docs(False)` / `require_setup_password(True)` / `database` / `tls` / `backup` / `max_upload_mb(100)` / `browser_idle_timeout_minutes(30)`。

## 12. CLI（24 个顶层命令组，`src/octop/cli/registry.py`）

`init`（引导安装）· `run`（前台启动）· `service`（systemd/launchd）· `config` · `user`（create/list/passwd/role/disable/delete）· `agent`（create/from-expert/list/use/start/stop/reload/delete/experts）· `chats`（list/get/create/send/**repl**）· `channel`（list/create/patch/delete/test + bind qq/wecom/weixin + feishu-setup）· `cron` · `provider` · `models`（presets/ollama-list/pull）· `skills`（每 agent 开关）· `admin`（overview/audit/**rotate-jwt-secret**）· `backup` · `plugin` · `bridge`（远程 peer）· `acp`（作为 ACP server 供 IDE 接入）· `captcha`（登录锁死逃生）· `memory`（list_agents/**slim**=备份并瘦身）· `cloud`（腾讯云凭据导入）· `migrate`（从 OpenClaw/Hermes 迁移）· `update` · `clean` · `completion`/`version`。

全局参数 `--user`（env `OCTOP_USER`）/ `--agent` / `--json`；CLI 采用**懒加载注册表**（`cli/main.py:57-73`）。

## 13. 备份

- `octop backup create [-o out.tar.gz] [--no-config|--no-workspaces|--no-skill-packages|--no-plugins|--no-knowledge] [--include-chats]`；`restore <archive> [--owner-user-id N] [--yes]`；`auto status|run`。
- 产物：单个 **`.tar.gz`**（非 zip），顶层 `manifest.json` 作为**第一个 tar member**，含 `config/` + `db/octop.db`（或 `db/octop.dump` pg_dump -Fc）+ `workspaces/` + `skill-packages/` + `plugins/` + `knowledge/`。
- 存 `~/.octop/backups/`，命名 `octop-backup-<UTC时间戳>.tar.gz`；跳过 `.git/node_modules/.venv/dist/build` 等。
- 恢复**保留 JWT secret**（`infra/backup/snapshot.py:329`）→ 旧 token 仍有效；`--yes` 可无确认覆盖 DB 与工作区。
- 自动备份调度器**只在 `octop run` 进程内生效**（`cli/commands/backup.py:112`）。
- `peek_backup_contents()` 只读首个 tar member；读不到默认"全包含"（`infra/backup/store.py:135`）。

## 14. 前端（dashboard）

| 项 | 内容 |
|---|---|
| 技术栈 | React 18 + TS 5.8 + Vite 6 + antd 5 + antd-style + Less Modules + react-router-dom 7 + i18next + vite-plugin-pwa + monaco + mermaid + xterm + recharts；vitest + @testing-library |
| 目录 | `dashboard/src/{api,assets,components,context,hooks,layouts,locales,pages,plugins,routes,styles,utils}`；页面按域分目录（`pages/Admin|pages/Agent|pages/Chat|pages/Control|pages/Settings|pages/Experts`） |
| 状态管理 | **无 Redux/Zustand**——React Context（`AgentContext`/`ThemeContext`/`LayoutModeContext`/`BackupOperationContext`/`ScrollContext`/`ServiceRestartContext`/`VoiceOutputContext`）+ ahooks |
| 路由 | `src/routes/index.tsx` 全量 `lazy()` 动态 import + `pathToKey` 映射 + `FULLSCREEN_PATHS`/`SELF_HEADER_PATHS`；`src/routes/prefetch.ts` 预取 |
| API 层 | `src/api/request.ts` 统一封装（Bearer 注入、`UNAUTHORIZED_EVENT`/`FORBIDDEN_EVENT`、`X-Octop-Access-Token` 滑动续期、`SetupRequiredError`）；`src/api/config.ts` `getApiUrl/getWsUrl`；`src/api/modules/*.ts`（60+ 模块）；`src/api/index.ts` 聚合成 `api` 对象 |
| i18n | 前端 `src/locales/{zh,en}.json` + `src/i18n.ts`（动态 import + 从后端注入 tools/skills 标签）；后端 `src/octop/i18n/{loader.py,en.json,zh.json,domains/*}` |
| 产物托管 | vite `build.outDir=../src/octop/dashboard`（`dashboard/vite.config.ts:73`）→ 打进 wheel → FastAPI catch-all 托管 SPA（`api/app.py:339-362`，`relative_to` 防穿越，sw.js/manifest.json/index.html 不缓存） |

## 15. 工程规范

- ruff：`pyproject.toml:132` line-length 100、target py312、select `E,F,W,I,B,UP,SIM,C4`、ignore E501。
- mypy：`strict=true`、`files=["src/octop"]`；排除 dashboard/专家库/插件；**十余个 router 模块单独 `disallow_untyped_defs=false`**（`:158-212`）。
- pytest：`testpaths=tests`、`asyncio_mode=auto`、markers `live/slow/postgresql`。
- Makefile：`all`/`lint`/`format`/`typecheck`/`test`(`-fast`/`-live`/`-affected`)/`precommit`/`build`/`build-frontend`/`build-wheel`/`publish`/`dev`/`install`/`install-hooks`/`clean`/`version`；另有 `install-online`（本地源码 + PyPI harness 混装）。
- pre-commit：`.pre-commit-config.yaml` 只有 ruff + ruff-format；真门禁在 `.githooks/pre-commit` → `make precommit`。
- CI：`.github/workflows/ci.yml` 仅 `pull_request` 触发；job = quality(py3.12)/helm(lint+4 种 template 组合)/test-windows/live-tests。

## 16. 已知坑（外贸伴需规避）

| # | 问题 |
|---|---|
| 1 | JWT 密钥文档说在文件、实际在 DB（目录根本不存在） |
| 2 | **护栏默认只 warn 不 block** —— 开箱不拦危险命令 |
| 3 | 护栏匹配引擎在外部包，DB 与磁盘缓存双写可能不一致 |
| 4 | PII 策略 Octop 侧只存不执行，权限键形同虚设 |
| 5 | `root_dir` 非 Linux 平台不是真沙箱（UI 不能写"沙箱"） |
| 6 | `assert_safe_host_path(restrict_to_home=False)` 允许任意绝对路径，注释自陈 |
| 7 | docker volumes 容器内外策略相反，同配置两套行为 |
| 8 | `octop run --host/--port` 有持久化副作用；曾因 config.json 尾逗号导致 database 段被清空（issue #730） |
| 9 | 恢复备份保留 JWT secret，旧 token 仍有效；`--yes` 可无确认覆盖 |
| 10 | manifest 读不出时默认"全包含"，可能覆盖未备份内容 |
| 11 | 密码 denylist 在 shell 与 Python 两处重复维护 |
| 12 | `init` 幂等判断依赖 SQLite 文件存在，PG 部署靠 `.initialized` 标记 |
| 13 | Windows `root_dir:"/"` 解析为当前盘根，可能与 workspace 不同盘 → virtual path 全拒 |
| 14 | 文档缺 `octop memory`/`octop cloud` 章节；configuration.md 无 tool_guard/HITL/PII 章节 |
| 15 | 解密失败静默返回密文原文，密文状态不可审计 |
| 16 | grep 补丁是运行时 monkey-patch，升级依赖易失效 |
| 17 | 核心安全逻辑全在外部预编译包，复核成本高 |
| 18 | HITL pending 纯内存 + pending_id 仅 16bit，重启即丢 |
| 19 | 错误 envelope 不统一（个别端点裸 HTTPException） |
| 20 | LOGIN_LOCKED 状态码实现 429 vs 文档 423 |

## 17. 外贸伴 v2 的关键改进点（相对 v1 文档集）

| # | v1 文档的做法 | v2 改法 | 依据 |
|---|---|---|---|
| 1 | 审批单存 `approvals` 表 | **仍落库**，但字段参考 Octop Record：pending_id 用 **UUID**（非 16bit）、status 四态、槽位唯一性 = session_key+thread_id+expert_id | Octop 重启即丢是缺陷，不能照抄 |
| 2 | 护栏默认按 deny 拒绝 | **默认 block**（fail-closed），Octop 的 warn 是缺陷 | `policy_store.py:18` |
| 3 | 错误 `{code,message}` | 统一 **`{"error":{"code","message","details"}}`** | `infra/errors.py:397` |
| 4 | 聊天走 SSE | **WebSocket 主通道 + SSE 辅助**（审批恢复/轨迹流） | `api/routers/chat/ws.py:54` |
| 5 | 记忆存控制面 memories 表 | **三层存储**：控制面 / checkpoint 库 / 记忆库（PG 下每专家 schema） | ADR-002 |
| 6 | 知识库自动注入上下文 | **默认工具触发式**（`search_knowledge`），可选自动注入开关 | `knowledge/tools.py:98` |
| 7 | 密码 bcrypt | **Argon2id** | `infra/users/password.py:10` |
| 8 | JWT 密钥存文件 | **存 DB secrets 表**（Fernet 分用途多钥） | `infra/server.py:856` |
| 9 | 无租约机制 | **cron 与通道都加租约**（90s/30s/25s 三常量） | `infra/db/lease.py` |
| 10 | 无 cron 限制说明 | 明确 **cron 场景不支持 HITL** | `cron/delivery.py:173` |
| 11 | 分块策略自定义 | 默认 **800 字符 / overlap 120**，但外贸合同按段落切 | `knowledge/chunk.py:6` |
| 12 | embedding 云 API | **本地 ONNX 默认 + 远程可选** | `knowledge/embed.py:17` |
| 13 | 备份 zip | **tar.gz + manifest 首个 member**，恢复默认不覆盖未备份内容 | `infra/backup/system_archive.py:52` |
| 14 | 技能 frontmatter 自定义 | 采 **`name`/`description`/`metadata.octop.*`**（对齐 Octop/生态） | `plugins/demo-greeting-skill` |
| 15 | 微信直接写主仓库 | **独立 adapter + 插件注册机制** | `docs/plugin-channels.md` |
| 16 | 隔离靠手写 where | 引入 **ScopedRepo 包装器**（构造绑 owner_id 自动加条件） | Octop 缺此层，是可超越点 |
