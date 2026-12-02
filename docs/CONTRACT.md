# 外贸伴（WaiMaoBan）模块契约（CONTRACT）v2.0

> 版本：**v2.0** | 日期：2026-11-25
> 本文档是各模块间的"合同"，Cursor 生成代码必须遵守。违反契约 = 返工。
> 技术依据：`docs/参考-Octop源码实证.md`（Octop v1.0.3b7 源码实证，17 节）。引用记号：〔§N〕= 实证第 N 节；`path:line` = Octop 源码路径:行号；〔外贸伴决策〕= 我们自己的选择；〔待确认〕= 尚未定案。
> 需求编号 FR-xx / NFR-xx 定义见 `docs/PRD.md`；架构细节见 `docs/技术方案.md`。

---

## 0. 契约总则

| # | 条款 | 说明 |
|---|---|---|
| 0.1 | **契约优先级** | `PRD.md`（要什么）> `技术方案.md`（怎么做）> `CONTRACT.md`（模块之间怎么配合）> `API.md`（对外接口）> `实施计划.md`（排期）。冲突时以上位为准，并在 CHANGELOG 记录。 |
| 0.2 | **可追溯** | 每条技术契约必须能追溯到实证笔记的某一节或 Octop 源码路径。**禁止臆造 Octop 外部包内部实现**〔§0〕。 |
| 0.3 | **fail-closed** | 安全相关路径**任何异常都按拒绝处理**，不得降级放行（§4）。 |
| 0.4 | **全中文** | 用户可见文案一律简体中文（NFR-05）。例外清单见 §6.2。 |
| 0.5 | **不修改上游** | 已发布的迁移脚本不可修改；已发布的事件名不可改名（§7.3）。 |

---

## 1. 模块依赖图（禁止反向 import）

### 1.1 依赖图

```mermaid
graph TB
    subgraph L0["装配层"]
        SRV["server.py<br/>进程装配与生命周期"]
        CLI["cli.py"]
    end

    subgraph L1["接口层"]
        API["api/<br/>routers + deps + jwt"]
        WS["api/ws<br/>WebSocket 端点"]
    end

    subgraph L2["编排层"]
        PR["agent/processor.py<br/>Processor"]
        RT["agent/runtime.py<br/>AgentRuntime"]
        CFG["agent/config.py<br/>build_agent_config"]
    end

    subgraph L3["能力层"]
        LLM["llm/<br/>LLMRunner + providers"]
        TB["tools/<br/>ToolBus + Registry"]
        SK["skills/"]
        KB["kb/"]
        MEM["memory/"]
        MCP["mcp/"]
        CH["channels/"]
        CR["cron/"]
        SEC["security/<br/>policy / rules / hitl / pii / paths"]
    end

    subgraph L4["基础层"]
        DB["db/<br/>pool / repos / migrations"]
        CFG2["config.py"]
        ERR["errors.py"]
    end

    SRV --> API & PR & CR & CH & LLM & DB & CFG2
    CLI --> CFG2 & DB & API
    API --> PR & DB & CFG2 & ERR
    WS --> PR & SEC
    PR --> RT & CFG & MEM & DB
    RT --> LLM & TB & CFG & DB
    CFG --> LLM & SK & KB & MEM & MCP & TB
    TB --> SEC & MCP & DB & ERR
    SEC --> ERR
    KB --> LLM & DB & SEC
    MEM --> DB
    SK --> TB & DB & SEC
    CH --> PR & DB & SEC
    CR --> PR & DB & ERR
    MCP --> DB & ERR
    DB --> CFG2 & ERR
    LLM --> CFG2 & ERR
```

### 1.2 硬规则

| # | 规则 | 判据 |
|---|---|---|
| 1.1 | **禁止反向 import** | 下层模块不得 import 上层。例：`llm` 不得 import `agent`；`db` 不得 import `tools`；`security` 不得 import `agent`。 |
| 1.2 | **只走公开接口** | 跨模块调用只允许用各模块 `__init__.py` 导出的类/函数，**禁止**触及其内部实现（禁止 `from waimaoban.agent.runtime import _private`）。 |
| 1.3 | **资源由 server 创建并注入** | 所有 IO 资源（DB 连接池、通道连接、调度器、HTTP 客户端）由 `server.py` 创建，通过构造函数注入（DI）。模块内**不得自行建连接**。 |
| 1.4 | **模块内不读全局配置** | 业务模块通过构造参数接收 `Settings` 快照，不在函数内部调用 `load_settings()`（避免测试时环境漂移）。 |
| 1.5 | **禁止跨层直接 SQL** | 业务模块禁止直接写 SQL；一律走 `db/` 的 repo 函数。repo 是唯一允许写 SQL 的地方。 |
| 1.6 | **安全层零依赖业务** | `security/` 不得 import `agent` / `api` / `channels` / `cron`，只能依赖 `errors` 与标准库。 |
| 1.7 | **LLM 层不依赖工具层** | `llm/` 不得 import `tools`；脱敏通过 `LLMRunner.set_redactor()` 注入回调实现〔现状 `src/waimaoban/llm/runner.py:43`〕。 |
| 1.8 | **通道层只依赖 Processor 接口** | `channels/` 不得 import `agent.runtime`；只 import `agent.processor` 的公开 `Processor` 类型。 |
| 1.9 | **单模块单一职责** | 每个模块 `__init__.py` 必须导出 `__all__`，未导出者视为私有。 |
| 1.10 | **无循环依赖** | 依赖图必须无环；出现环即视为分层被破坏，CI 用 import-linter 校验〔外贸伴决策〕。 |

### 1.3 分层职责速查

| 模块 | 职责一句话 |
|---|---|
| `server.py` | 进程装配与生命周期：建池、跑迁移、装载各服务、注册路由、优雅关闭。 |
| `config.py` | `Settings`（env > config.json > 默认）、数据目录布局、原子写与密钥文件权限。 |
| `errors.py` | 业务异常族 + `error_to_message()` 中文转换器（唯一用户可见文案出口）。 |
| `db/` | 连接池（Protocol + SQLite/PG）、迁移执行器、repo、ScopedRepo 包装器。 |
| `agent/processor.py` | 统一消息路由、运行时装载、状态推进、崩溃恢复、会话占用管理。 |
| `agent/runtime.py` | 单专家回复循环：流式生成 + 工具轮次 + 审批挂起/恢复 + 落库。 |
| `agent/context.py` | 上下文组装（人设/窗口/记忆/技能/KB）与 token 预算压缩。 |
| `agent/config.py` | `build_agent_config()`：单一装配入口，返回 tools/prompt/预算。 |
| `llm/` | 模型接入：Provider 协议、流式、工具协议归一、向量、用量回写。 |
| `tools/` | 工具注册表 + 总线：分发、护栏、审批门控、审计、重试。 |
| `security/` | 安全层：策略模型、护栏匹配、HITL 状态机、PII、路径防护、技能扫描。 |
| `skills/` | 技能：SKILL.md 解析、安装校验、prompt 渲染、市场客户端。 |
| `kb/` | 知识库：解析、分块、向量化、索引、检索、引用溯源。 |
| `memory/` | 长期记忆：写入、检索、导入导出（Layer 3 存储）。 |
| `channels/` | 通道：BaseChannel 抽象、适配器、限流、租约、投递。 |
| `cron/` | 定时任务：trigger 语法、调度器、对账、租约、投递。 |
| `mcp/` | MCP 客户端与工具挂载。 |
| `api/` | HTTP 层：routers、deps（鉴权与权限）、错误封套、WebSocket 端点。 |
| `cli.py` | 命令行：init / run / backup / user / agent / skills。 |

---

## 2. 线程 / 协程模型

### 2.1 总体

| 项 | 约定 |
|---|---|
| 主进程 | **单进程 = uvicorn 事件循环（asyncio）**。`api/`、`agent/`、`channels/`、`cron/` 内**一律 async**。 |
| 阻塞工作 | CPU 密集或同步阻塞（PDF 解析、embedding 批处理、ZIP 解压、文件 IO）必须用 `asyncio.to_thread(...)` **或**独立线程/子进程。**禁止**在事件循环里同步阻塞。 |
| 调度器 | APScheduler **`AsyncIOScheduler` 挂到同一事件循环**（不另起线程、不用 BackgroundScheduler）。 |
| 微信桥 | **独立 Node 子进程**，经 stdin/stdout **JSON 行协议**通信；崩溃自动重启，不影响主进程。 |
| SQLite | 事件循环内只用异步驱动（aiosqlite）；不阻塞等待。 |

### 2.2 规则细则

| # | 规则 | 依据 / 说明 |
|---|---|---|
| 2.1 | 任何 `async def` 内禁止出现 `time.sleep`、同步 `requests`、同步大文件读、CPU 密集计算 | cursor-rules 10-backend 第 3 条 |
| 2.2 | 阻塞工作统一入口 `await asyncio.to_thread(fn, *args)` | 现状已用〔`src/waimaoban/agent/runtime.py:149`〕 |
| 2.3 | **不得用 `run_in_executor` 的默认线程池做长任务**（PDF/embedding）；长任务用独立进程 | 避免线程池耗尽拖垮 WebSocket |
| 2.4 | wechaty 子进程**必须**可被单独杀死并自动拉起；主进程**不得**安装 Node 依赖 | v1 风险 R-18 |
| 2.5 | 子进程通信协议：**每行一个 JSON 对象**，字段 `type` / `payload`；主进程对**非法行直接丢弃并计数**，不崩溃 | 〔外贸伴决策〕 |
| 2.6 | 所有长连接（通道、LLM 流）必须有**超时与取消路径**；`stop` 事件必须能中断流式生成 | v1 `AgentRuntime._generate` 已用 `stop.is_set()`〔`src/waimaoban/agent/runtime.py:163`〕 |
| 2.7 | 优雅关闭顺序：**通道 → 调度器 → 处理器（drain）→ KB → MCP → DB** | 现状 `server.py:149-165` |
| 2.8 | 关闭时**等待在途任务**（`drain`），超时后强制取消并写审计 | v1 `Processor.drain`〔`src/waimaoban/agent/processor.py:130`〕 |
| 2.9 | 单个专家的运行**按 `(agent_id, thread_id)` 串行**；不同线程可并行 | 〔§1 `infra/agents/manager.py:1348` `_thread_execution_lock`〕 |
| 2.10 | 同一**会话**同一时刻只允许一次生成（`Processor.open_run` 占用） | v1 `src/waimaoban/agent/processor.py:89` |

---

## 3. 状态机

### 3.1 消息处理状态机

```mermaid
stateDiagram-v2
    [*] --> received: 入站消息落库
    received --> routing: 路由到专家
    routing --> context_building: 专家校验通过
    routing --> failed: 专家停用/不存在/无模型
    context_building --> llm_streaming: 上下文组装完成
    llm_streaming --> tool_pending: 模型请求工具
    llm_streaming --> done: 无工具调用，输出完成
    tool_pending --> approval_wait: 命中审批门控
    tool_pending --> tool_done: 普通工具执行完毕
    approval_wait --> tool_done: 用户批准
    approval_wait --> tool_done: 用户拒绝（fail-closed）
    approval_wait --> failed: 审批超时（按拒绝处理 + 写审计）
    tool_done --> llm_streaming: 带工具结果继续下一轮
    llm_streaming --> failed: 模型不可用
    done --> [*]
    failed --> [*]
```

| 项 | 契约 |
|---|---|
| 状态落库 | `thread_messages.status`（v2 canonical：`thread_messages` + `thread_history_projection.status`） |
| 崩溃恢复 | 进程启动时，凡非 `done`/`failed` 的消息标记 `failed`，原因"服务重启中断"〔v1 `Processor.recover`〕 |
| `approval_wait` 超时 | **5 分钟**（v1 `_APPROVAL_TTL`）→ 自动 deny（fail-closed）+ 写审计〔cursor-rules 00-core 第 2 条〕 |
| 审批超时上限 | v2 与 HITL TTL（1800s）**分层**：审批单 TTL 1800s（与 Octop 对齐〔§6 `:13`〕），但**Web 前端交互超时 5 分钟**即提示用户"审批已超时，将被拒绝"。二者不得混用同一常量〔外贸伴决策，见 §3.5〕 |
| 循环上限 | 工具轮次 ≤ 40 连击 / 迭代上限 `max_iters`〔§1 `settings/runtime_limits.py:290`〕；超限注入 error ToolMessage 并结束本轮〔§1 `middleware/consecutive_tool_call.py:39`〕 |

### 3.2 专家生命周期

```mermaid
stateDiagram-v2
    [*] --> created: 创建专家（建工作区）
    created --> active: 首次对话 / 显式启用
    active --> disabled: 停用
    disabled --> active: 重新启用
    created --> deleted: 软删
    active --> deleted: 软删
    disabled --> deleted: 软删
    deleted --> [*]: 工作区保留 30 天
```

| 项 | 契约 |
|---|---|
| `disabled` 专家 | **不接收任何入口消息**（Web / IM / cron 均拒），返回中文提示"该专家已停用"。 |
| `deleted` | **软删**；工作区目录保留 **30 天**后清理〔v1 CONTRACT §5 沿用〕。 |
| 运行时重建 | 状态变更后立即 `Processor.upsert()` / `drop()`〔v1 `src/waimaoban/agent/processor.py:73`〕。 |
| 并发保护 | 专家级生命周期锁，防止"正在回复时被删"〔§1 `infra/agents/manager.py:1341` `_lifecycle_lock_for`〕。 |

### 3.3 通道生命周期

```mermaid
stateDiagram-v2
    [*] --> configuring: 创建通道
    configuring --> connecting: 启用
    connecting --> connected: 连接成功
    connecting --> reconnecting: 连接失败（不足 10 次）
    connected --> reconnecting: 运行中断线
    reconnecting --> connecting: 退避后重试
    reconnecting --> disabled: 连续失败 10 次
    connected --> disabled: 手动停用
    disabled --> connecting: 重新启用
    disabled --> [*]: 删除（清理凭据）
```

| 项 | 契约 |
|---|---|
| 退避 | 指数退避 **1s / 2s / 4s / 8s / 16s / 32s / 60s 封顶**〔v1 `src/waimaoban/channels/base.py:10`〕。 |
| 失败上限 | 连续失败 **10 次** → `disabled` 并在 Web 告警〔v1 `FAIL_LIMIT`〕。 |
| 租约 | 启用前必须 claim 通道租约；失败即不接管〔§5 `infra/gateway/gateway.py:837`〕。 |
| 凭据 | 通道凭据只存 `secrets/`，删除通道时**必须**一并删除凭据文件〔v1 `ChannelManager.remove`〕。 |
| 限流 | 单用户 60 秒内最多 **10 条**〔v1 `RateGate`〕；Telegram 单 chat **1 req/s**〔§5〕。 |
| 未接驱动 | 未注册的通道类型**保持 `configuring` 且不访问外网**〔v1 `RESERVED_TRANSPORT`〕。 |

### 3.4 审批（HITL）状态机

```mermaid
stateDiagram-v2
    [*] --> pending: 命中审批门控，建审批单（UUID，status=pending）
    pending --> approved: 用户批准
    pending --> rejected: 用户拒绝
    pending --> expired: TTL 到期（1800s，惰性 GC）
    pending --> expired: 进程重启（启动时统一置 expired）
    pending --> expired: 会话结束 / 生成被取消
    approved --> [*]: 执行工具 + 写审计
    rejected --> [*]: 不执行 + 写审计
    expired --> [*]: 不执行 + 写审计（fail-closed）
```

| 项 | 契约 | 依据 |
|---|---|---|
| 状态集合 | `pending` / `approved` / `rejected` / `expired`（**四态**） | 〔§6 `:11`〕 |
| 存储 | **DB `approvals` 表**（非内存） | 〔§2 ADR-002；§17 改进点 1〕 |
| pending_id | **UUID4**（Octop 为 16bit `token_hex(2)`，不采纳） | 〔§6 `:111`；§17 改进点 1〕 |
| TTL | **1800 秒** | 〔§6 `:13`〕 |
| 槽位唯一性 | `session_key + thread_id + agent_id` | 〔§6 `:16`；§17 改进点 1〕 |
| 同动作幂等 | JSON 规范化比较（`_actions_equivalent` 语义） | 〔§6 `:38`〕 |
| 决策类型 | `approve` / `edit` / `reject` / `respond` | 〔§6 `infra/agent_mcp/protocol.py:68`〕 |
| 重启处理 | 启动时把仍 `pending` 的审批**一律置 expired**（不得因重启而被批准） | v1 `ToolBus.expire_open`〔`src/waimaoban/tools/bus.py:92`〕 |
| 自动批准 | 会话级自动批准**最多 8 轮**；**命令护栏永不自动批准** | 〔§6 `coordinator.py:150,80`〕 |
| 恢复端点 | `POST /api/agents/{agent_id}/chat/hitl/resume`（SSE），body `{thread_id, pending_id, decisions}` | 〔§6 `api/routers/chat/routes.py:227`〕 |
| 失效处理 | pending 不存在 → SSE error + `hitl.expired`；决策非法 → **400** | 〔§6 `infra/gateway/hitl/coordinator.py:226`〕 |
| 决策归属 | 只有审批单所属用户（或其 owner）可决策；他人决策一律 403 | 〔外贸伴决策，配合 §6.4 ScopedRepo〕 |

### 3.5 cron 任务状态

```mermaid
stateDiagram-v2
    [*] --> enabled: 创建并启用
    enabled --> disabled: 手动停用
    disabled --> enabled: 重新启用（重算 next_run）
    enabled --> running: 到点，claim 租约成功
    running --> enabled: 执行成功（finish_run）
    running --> enabled: 执行失败（写 last_error）
    running --> skipped: 上一次仍在执行（claim 失败）
    running --> expired: 丢租约 → 取消执行
    enabled --> deleted: 删除
    disabled --> deleted: 删除
    deleted --> [*]
```

| 项 | 契约 | 依据 |
|---|---|---|
| 执行前置 | 必须 **claim 执行租约**成功才执行；失败即跳过并记"上一次还在执行" | 〔§9 `infra/cron/manager.py:347`〕 |
| 续租 | 执行中每 **30 秒**续租 | 〔§5 `db/lease.py` `RENEW_SECONDS`〕 |
| 丢租约 | **取消正在执行的任务**（不写结果） | 〔§9 `_execute_claimed` 后台 `_renew()`〕 |
| 结果落库 | 校验 token，不符抛 `CRON_ALREADY_RUNNING` | 〔§9 `infra/cron/job.py:79`〕 |
| HITL | **不支持**：命中审批门控一律拒绝并写审计 | 〔§9 `delivery.py:173-176`〕 |
| 超时 | **300 秒**（5 分钟），超时终止并写 `last_error` | v1 `RUN_TIMEOUT_SECONDS` |
| 一次性任务 | misfire 宽限 24 小时；过期按 `one_shot_disposition` 处置（schedule / close / miss） | 〔§9 `trigger.py:17-19,119`〕 |
| 周期任务 | misfire 宽限 60 秒 | 〔§9 `trigger.py:17-19`〕 |
| 对账 | 每 **25 秒 + rand(0,5)** 与 DB 对账，补挂 / 移除 / 补跑 | 〔§9 `infra/cron/manager.py:162`〕 |

---

## 4. 错误传播

### 4.1 错误类型体系

```mermaid
graph TB
    E["LebanError（基类）"]
    E --> AE["AuthError<br/>未登录 / 失效 / 越权"]
    E --> CE["ConfigError<br/>配置或参数无效"]
    E --> LE["LLMError<br/>provider / retryable"]
    E --> TDE["ToolDeniedError<br/>护栏或权限拒绝"]
    E --> ATE["ApprovalTimeoutError<br/>审批超时"]
    E --> SE["StorageError<br/>控制面数据库"]
    E --> CHE["ChannelError<br/>通道故障"]
    LE --> LAE["LLMAuthError"]
    LE --> LRE["LLMRateLimitError"]
    LE --> LPE["LLMProtocolError"]
```

| 错误 | HTTP 状态 | `code` | 触发场景 |
|---|---|---|---|
| `AuthError` | 401（越权 403 / 不存在 404） | `unauthorized` / `forbidden` / `not_found` | token 无效、purpose 不符、越权访问他人资源 |
| `ConfigError` | 400 | `config_error` | 配置缺失、参数非法、专家未绑模型、状态机拒绝 |
| `LLMError` | 502 | `llm_error` | 上游模型失败 |
| `LLMAuthError` | 400 | `llm_auth` | API Key 无效 → 文案"模型 API 密钥无效，请在 设置→模型 中检查" |
| `LLMRateLimitError` | 429 | `llm_rate_limit` | 上游限流 |
| `LLMProtocolError` | 502 | `llm_protocol` | 响应格式不合法（如 embedding 缺项） |
| `ToolDeniedError` | 403 | `tool_denied` | 护栏命中 / 路径越界 / 工具不存在 |
| `ApprovalTimeoutError` | 403 | `approval_timeout` | 审批超时 |
| `StorageError` | 500 | `storage_error` | 控制面库故障 |
| `ChannelError` | 400 | `channel_error` | 通道不可用、限流 |
| 未分类异常 | 500 | `internal_error` | 兜底；**不暴露 traceback** |

> 状态码与 code 的映射表与 `docs/技术方案.md` §18.3 保持一致。

### 4.2 统一错误封套

```json
{ "error": { "code": "AGENT_NOT_FOUND", "message": "专家不存在或已被删除", "details": {} } }
```

| 规则 | 说明 | 依据 |
|---|---|---|
| **禁止裸 `HTTPException`** | router 中不得直接 `raise HTTPException(...)`；只抛业务异常，由全局 handler 统一转封套 | 〔§4；坑 #19〕 |
| 中间件自建封套 | JWT 中间件直接返回 `JSONResponse`、**绕过** exception handler，必须自己构造同构封套 | 〔§4 `api/middleware/jwt_auth.py:64`〕 |
| `code` 是契约 | 稳定英文机读标识，发布后**不得改名或复用** | 〔§4 `infra/errors.py:13` `ErrorCode(StrEnum)`〕 |
| `message` 全中文 | 恒为简体中文（NFR-05）；不接受 `Accept-Language` 切换 | 〔§4；NFR-05〕 |
| `details` 只放安全信息 | 不得含路径、SQL、token、provider 原始报文 | 〔外贸伴决策〕 |
| 原始异常 | 只进日志（`logger.warning/exception`），**不进响应** | v1 `error_to_message`〔`src/waimaoban/errors.py:49`〕 |

### 4.3 fail-closed 原则清单（必须拒绝，不得降级）

| # | 场景 | 必须行为 | 依据 |
|---|---|---|---|
| F-01 | **护栏命中**（`block` 模式） | 直接拒绝 + 写审计，**不**"仅告警继续" | 〔§10；坑 #2〕 |
| F-02 | **护栏规则文件/配置无效** | 拒绝全部命令 | v1 `ToolGuard`〔`src/waimaoban/tools/guard.py:52-58`〕 |
| F-03 | **审批超时未决** | 按**拒绝**处理 + 写审计 + 回给模型"审批超时，已拒绝执行" | cursor-rules 00-core 第 2 条；AC-05 |
| F-04 | **进程重启后仍 pending 的审批** | 置 `expired`，**不得**因重启而被批准 | v1 `ToolBus.expire_open` |
| F-05 | **工具不存在 / 当前专家不可用** | 返回"工具不存在或当前专家不可用"并写审计，**不**静默跳过 | v1 `ToolBus.begin`〔`src/waimaoban/tools/bus.py:106`〕 |
| F-06 | **路径越界 / 命中 denylist / 符号链接外跳** | 抛 `ToolDeniedError`，**不**退化为"改个路径再试" | 〔§10 `infra/utils/host_dirs.py:191`〕 |
| F-07 | **JWT 缺 `purpose` 或 `purpose` 不符** | 拒绝（**不**降级为"当作 access 处理"） | 〔§3 `:11-17,44`〕 |
| F-08 | **token 版本号（password_version / mfa_version）与 DB 不一致** | 拒绝（改密码即全量失效） | 〔§3 `api/deps.py:141-156`〕 |
| F-09 | **权限键不在白名单** | **立即 `RuntimeError`**（防拼写错误静默放权） | 〔§3 `api/deps.py:226`〕 |
| F-10 | **cron 场景命中审批门控** | 拒绝该工具 + 写审计，**不**等待人工 | 〔§9 `delivery.py:173-176`〕 |
| F-11 | **命令护栏规则命中** | **永不自动批准**（即使会话级自动批准开启） | 〔§6 `infra/gateway/hitl/coordinator.py:80` `_TOOL_GUARD_MARKERS`〕 |
| F-12 | **embedding 结果缺项 / 重复 index** | 整体失败，**不**用残缺结果入库 | 〔§8 `knowledge/embed.py`〕 |
| F-13 | **技能 ZIP 任一安全校验不通过** | 拒绝安装并清理临时目录 | 〔§7 `:202-229`〕 |
| F-14 | **技能正文命中"忽略指令 / 索取密钥 / 指向 secrets 目录"** | 拒绝安装 | v1 `loader._warnings` + v2 `skill_scan` 分片 |
| F-15 | **解密失败（Fernet InvalidToken）** | 抛错 + 写审计，**不得**把密文当明文返回 | 〔§10 `fernet.py:73-80`；坑 #15〕 |
| F-16 | **迁移脚本执行失败** | 整体回滚该条并中止启动，**不**跳过继续 | 〔§2 迁移机制〕 |
| F-17 | **知识库未命中但库已就绪** | 明确回答"知识库中没有相关内容"，**禁止编造** | AC-04；v1 `kb/texts.py` |
| F-18 | **未注册驱动的通道类型** | 保持 `configuring`，**不访问外网** | v1 `ReservedTransport` |
| F-19 | **跨盘 root_dir / workspace 配置** | 拒绝启动并给出中文错误 | 〔§16 坑 #13〕 |
| F-20 | **模型服务不可用且无备选** | 本轮失败 + 中文错误，**不**返回半截内容假装成功 | 〔§1 `infra/agents/manager.py:4832` 故障转移语义〕 |

### 4.4 中文用户可见错误转换器契约

```python
def error_to_message(exc: Exception) -> str:
    """把异常转成可展示给用户的简体中文，不包含堆栈。"""
```

| 规则 | 说明 |
|---|---|
| 输入 | 任意 `Exception` |
| 输出 | **非空简体中文句子**，面向"外贸业务员"而非开发者 |
| 禁止 | traceback、异常类名、文件路径、SQL、token、provider 原始报文、英文原文 |
| 已本地化的业务异常 | `LebanError.message` **原样返回**（业务层已写好中文） |
| 未分类异常 | 返回固定兜底文案"服务内部错误，请稍后重试" |
| 附带日志 | 分类信息写日志，不写进返回值 |

**文案质量要求**（可直接给用户看的必须是"可操作"的）：

| 场景 | 合格文案 |
|---|---|
| API Key 无效 | "模型 API 密钥无效，请在 设置→模型 中检查" |
| 专家停用 | "该专家已停用" |
| 审批超时 | "审批超时，已拒绝执行" |
| 知识库未命中 | "知识库中没有相关内容" |
| 越权 | "你没有权限访问该资源" |

> 转换器是**唯一**用户可见文案出口：HTTP 响应体、WS `error` 事件、SSE `error` 帧、IM 回复、通知文案**全部**经由它或同一套文案表。〔外贸伴决策〕

---

## 5. 资源生命周期表

| 资源 | 创建 | 释放 | 契约 |
|---|---|---|---|
| **DB 连接池** | `server.lifespan` 启动时 `await database.connect()` | 进程退出（`wal_checkpoint(TRUNCATE)` 后关闭） | 唯一连接池；模块不得自建〔§1 规则 1.3〕 |
| **迁移执行** | 启动时 `run_migrations` | 一次性 | 失败即中止启动 |
| **LLM Provider 客户端** | `LLMRunner` 按 `providers` 表惰性创建 | 单次调用结束即关闭（或进程退出） | 测试可注入 `FakeProvider` 覆盖 |
| **专家运行时（AgentRuntime）** | `Processor.load_active()` 从 DB 重建 | 专家删除时 `drop()` | 状态变更即 `upsert`/`drop` |
| **专家工作区目录** | 创建专家时 `agents/<id>/` | 软删后**保留 30 天** | 已存在 `SOUL.md` 时不覆盖〔v1 `Expert.ensure_workspace`〕 |
| **审批等待（Future）** | `ToolBus.begin` 创建 | `complete`/`_settle` 结束 | 启动时未决审批一律 `expired` |
| **TG Bot 会话** | `ChannelManager` 启动已启用通道时 | 通道禁用 / 进程退出 | 退避重连，10 次失败转 disabled |
| **wechaty 子进程** | 同上 | 通道禁用时 kill；崩溃自动重启 | 独立进程，主进程无 Node 依赖 |
| **APScheduler** | 启动时 `startup()` 并从 `cron_jobs` 重建 | 进程退出（`shutdown(wait=False)` + 取消在途任务） | 挂同一事件循环 |
| **cron 在途任务** | 每次触发 `_spawn` | 完成 / 失败 / 超时 / 取消 | 300 秒超时 |
| **知识库索引（向量）** | 文档摄取完成时写 sidecar | 删除文档时删对应块 | SQLite sidecar / pgvector 双轨 |
| **长期记忆** | 写入即持久化（Layer 3） | 专家软删时保留 | 随工作区导出 JSONL |
| **MCP 客户端** | `McpService.startup()` | `McpService.shutdown()` | 启停顺序在关闭时先于 DB |
| **审计日志** | 每次工具调用 / 决策 / 拒绝 | 不删除（审计不可删） | 只记条数与摘要，不记密钥原文 |

**关闭顺序（硬约束）**：通道 → 调度器 → Processor（drain）→ KB → MCP → DB。倒序关闭会导致"还在写库但连接已关"。〔v1 `server.py:149-165` 现状已符合〕

---

## 6. i18n 与界面规范

### 6.1 中文界面硬约束

| # | 约束 |
|---|---|
| 6.1.1 | **所有用户可见字符串**必须是简体中文：UI 文案、错误提示、placeholder、aria-label、空状态、加载态、确认弹窗、通知、邮件/IM 回复模板、CLI 输出。 |
| 6.1.2 | **禁止**在代码里留"TODO 翻译"；发现英文用户文案 = 验收不通过（cursor-rules 00-core 第 1 条）。 |
| 6.1.3 | 错误文案经 `error_to_message()` 或统一文案表产出，**禁止**直接把异常 `str(e)` 抛给用户。 |
| 6.1.4 | 前端 API 错误解析**只实现一套** envelope 解析（§4.2），不做多格式兼容。 |
| 6.1.5 | 日期、时间、货币单位按 `Asia/Shanghai` 展示；金额保留两位小数并标注币种。 |
| 6.1.6 | 界面中出现的**术语**用外贸行业习惯说法："信用证 / 商业发票 / 装箱单 / 提单 / 产地证 / 保险单 / 询盘 / 报价单 / 订单 / 跟单"，不用英文缩写（必要的协议名除外，如 UCP600、Incoterms 2020）。 |
| 6.1.7 | UI 文案**禁止**使用"沙箱"字样，除非运行在 Linux + bubblewrap 环境（见 §6.3）。 |
| 6.1.8 | 知识库未命中的统一话术："知识库中没有相关内容"；命中时必须显示来源文件名与段落序号。 |

### 6.2 例外清单（允许非中文的场合）

| 类别 | 例子 |
|---|---|
| 代码标识符 | 变量名、函数名、类名、表名、字段名 |
| 协议与技术名 | HTTP 头、方法名、协议常量、OpenAI / MCP / JWT / SSE / WebSocket / APScheduler / Argon2id / Fernet |
| API 路径与 JSON 字段 | `/api/experts`、`{"error":{"code":...}}` |
| 错误 `code` | `AGENT_NOT_FOUND` 等稳定机读标识（**必须英文**，跨语言稳定） |
| 第三方库内部文案 | FastAPI / Pydantic 自动生成的校验信息（**必须**被统一封套覆盖后再返回） |
| 技术栈名 | React / Vite / AntD / SQLite / PostgreSQL |
| 日志 | 允许英文技术术语，但**必须**带中文上下文；禁止把原始异常直接 dump 给终端用户 |
| 数据内容本身 | 用户上传的文档原文、模型返回的原文——**不翻译、不改写** |

### 6.3 隔离级别文案约束

| 运行环境 | 允许的文案 | 禁止的文案 |
|---|---|---|
| Linux + bubblewrap | "操作系统级隔离（bubblewrap）" | — |
| 其他平台 | "仅工具路径限制" / "工作区访问范围限制" | "沙箱"、"sandbox"、"完全隔离"、"安全沙箱" |

〔§10；坑 #5〕——此约束来自 Octop 源码注释的明确要求，外贸伴落成 UI 硬约束。

---

## 7. 兼容性承诺

### 7.1 Python 与依赖

| 项 | 承诺 |
|---|---|
| Python | **3.12+**（NFR-07）；ruff `target py312`〔§15 `pyproject.toml:132`〕 |
| 类型检查 | mypy `strict=true`，范围 `src/waimaoban`〔§15〕 |
| 依赖锁 | `uv.lock` / `requirements.txt` **带版本号**；升级依赖必须单独 PR 并跑全量 CI |
| 依赖范围 | **禁止**引入 `octop-harness` / `octop-memory` / `octop-gateway` / `octop-browser` / `langgraph` / `deepagents`（见 §9） |
| 新增依赖 | 必须在 PR 描述里说明：许可证、是否引入传递依赖、是否影响离线部署 |

### 7.2 数据库与迁移

| 项 | 承诺 |
|---|---|
| schema 变更 | **必须**走迁移脚本（`waimaoban migrate`），**禁止**直接改表 |
| 脚本命名 | `NNN_description.sql` 与 `NNN_description.pg.sql` **成对**〔§2 迁移机制〕 |
| 已发布脚本 | **不可修改、不可删除**（v1 迁移文件头已写明此约束） |
| 版本跟踪 | 单表 `_schema_version(version)`〔§2〕 |
| SQLite 加列 | 必须配套 `_ensure_*_schema()` 幂等助手（因 `ALTER TABLE ADD COLUMN` 无 `IF NOT EXISTS`）〔§2 `migrate.py:2494-2523`〕 |
| 版本号单调 | 迁移序号只增不减；回滚只通过"新增反向迁移"，不删旧脚本 |
| 数据目录 | `~/.waimaoban/` 结构变更需在 CHANGELOG 记录并提供迁移说明 |

### 7.3 前后端契约（禁止改名清单）

#### 7.3.1 SSE 事件名（**禁止改名 / 删除 / 复用**）

| 事件名 | 载荷 | 用途 |
|---|---|---|
| `token` | `{"delta": "..."}` | 增量文本 |
| `tool_call` | `{"name","args","call_id"}` | 工具调用开始 |
| `approval` | `{"approval_id","tool","args"}` | 待审批 |
| `refs` | `[{"doc","chunk","quote"}]` | 知识库引用 |
| `done` | `{"message_id","usage"}` | 完成 |
| `error` | `{"code","message"}` | 错误 |

> 这些是 v1 已在用的 SSE 事件名〔`docs/API.md` v1〕，v2 **继续沿用**；cursor-rules 10-backend 第 6 条同样锁定。〔外贸伴决策〕

#### 7.3.2 WebSocket 事件名与关闭码（**禁止改名 / 改码**）

| 客户端 → 服务端 | 服务端 → 客户端 | 关闭码 |
|---|---|---|
| `user_turn` | `pong` | **4001** 鉴权失败 |
| `ping` | `turn.started` | **4003** 越权 |
| `subscribe` | `turn.resumed` | **1011** 未就绪 |
| `cancel` | `turn.ended` | |
| `steer_remove` | `steer.ack` / `steer.queued` / `steer.drained` / `steer.discarded` / `steer.removed` / `steer.rejected` / `steer.queue_snapshot` | |
| | `error` / `done` | |

〔§4〕事件名与关闭码均为前后端契约。

#### 7.3.3 其他禁止改名的标识

| 类别 | 禁止改动的内容 |
|---|---|
| 错误 `code` | 所有已发布的 `ErrorCode` 字符串；**不得改名、不得复用给别的语义**〔§4 `infra/errors.py:13`〕 |
| 事件类型 | `StreamEvent` 的 `kind` 取值（token / tool_calls / done / error）〔v1 `src/waimaoban/agent/events.py`〕 |
| 权限键 | `security_*` 与各领域权限键字符串；**新增只能追加**〔§3 `infra/users/permissions.py:56`〕 |
| 迁移文件 | 已发布的 `NNN_*.sql` 文件名与内容 |
| 配置键 | `config.json` 的键名；新增只能追加，删除需 CHANGELOG + 迁移说明 |
| DB 表名 / 列名 | 已发布迁移创建的表与列；改名 = 破坏性变更 |
| 表单字段 | API 请求/响应字段名（以 `docs/API.md` 为准） |

#### 7.3.4 破坏性变更的判定

以下任一情形 = **破坏性变更**，必须升 major 版本 + CHANGELOG 写迁移说明：

- 删改事件名、关闭码、错误码、权限键、配置键、DB 表/列名
- 改变错误封套结构
- 改变认证方式或 token 载荷语义（如新增必填 `purpose`）
- 改变数据目录布局且无迁移脚本

### 7.4 变更流程

| 步骤 | 要求 |
|---|---|
| 1 | 提 PR，描述里注明是否触及本节禁止改名清单 |
| 2 | 触及 → 需要 CHANGELOG 条目 + 迁移说明 + 前后端同步改动 |
| 3 | CI 全绿（lint / typecheck / test） |
| 4 | 涉及前后端契约的改动，**同 PR 内**更新 `docs/API.md` 与前端消费代码 |

---

## 8. 测试契约

### 8.1 分层与目录

| 层 | 位置 | 要求 |
|---|---|---|
| 单元测试 | `tests/unit/test_<module>/` | **每个模块**都有对应目录；覆盖正常路径 + 至少一条 fail-closed 路径 |
| 集成测试 | `tests/integration/` | 核心路径必须有（见 §8.3） |
| 前端测试 | `dashboard/src/**/*.test.ts(x)` | vitest + @testing-library〔§14〕 |
| 标记 | pytest `markers`：`live`（真实外部调用）/ `slow` / `postgresql`〔§15〕 | 与 Octop 一致 |

### 8.2 禁止真实调用云 API

| 规则 | 说明 |
|---|---|
| **禁止**在 CI 中调用真实云模型 API | 违反即 CI 失败 |
| LLM 层测试 | **必须**注入 `FakeProvider`（v1 已有 `src/waimaoban/llm/fake.py`） |
| Embedding 测试 | **必须**用 `FakeEmbedder`（v1 已有 `src/waimaoban/kb/embedder.py`）——同一段文字恒得同一向量 |
| Provider 覆盖 | `LLMRunner.use_provider(name, provider)` 注入测试替身〔v1 `src/waimaoban/llm/runner.py:39`〕 |
| 需要真实 Key 的验证 | 只能放在 `live` 标记的测试里，**默认不执行**，需显式 `-live` |
| 密钥 | 测试用假 Key；**禁止**把真 Key 写进测试或 `.env` 提交 |

### 8.3 核心路径集成测试清单（**必须全部存在且全绿**）

| # | 测试文件 | 覆盖内容 | 对应验收 |
|---|---|---|---|
| T-01 | `test_boot.py` | 启动 → 迁移 → 健康检查 200；`waimaoban init` 建管理员 | AC-01 |
| T-02 | `test_chat.py` | 建专家 → 发消息 → **流式返回** → 消息落库 | AC-01 |
| T-03 | `test_isolation.py` | 两个用户互相看不到对方会话 / 专家 / 记忆 / 文件 | AC-02 |
| T-04 | `test_acceptance.py` | 端到端验收场景集合 | AC-01~AC-06 |
| T-05 | `test_tools_bus.py` | **未批准前 shell 不执行**；超时 = 拒绝 + 留痕 | AC-05 |
| T-06 | `test_kb.py` | 命中带引用；未命中明确答复"知识库中没有相关内容" | AC-04 |
| T-07 | `test_cron.py` | 到点执行；**重启后任务自动恢复**并按点执行 | AC-06 |
| T-08 | `test_backup.py` | 备份 → 恢复 → 数据一致；**恢复后旧 JWT token 失效** | NFR-02 / R-08 |
| T-09 | `test_dashboard.py` | 前端产物挂载正常，路径穿越被拒 | NFR-07 |
| T-10 | `test_mcp.py` | MCP 工具挂载与调用；MCP 工具同样受护栏与审批约束 | FR-10 |
| T-11 | `test_packs.py` | 外贸包 / 跨境包资产安装与生效 | FR-15 / FR-K01~K06 |
| T-12 | `test_channels.py` | 通道归一化、限流、租约 claim/释放、wechaty 子进程被杀后可恢复 | FR-11 / R-18 |
| T-13 | `test_security.py` | 护栏默认 **block**；配置无效全拒；PII 脱敏生效；路径穿越被拒 | FR-13 / R-01 / R-06 / R-11 |
| T-14 | `test_lease.py` | cron 与通道租约：抢占、续租、**丢租约取消执行** | §3.5 |
| T-15 | `test_migration.py` | 迁移幂等：重复执行不报错、不重复加列 | §7.2 |

### 8.4 CI 命令

```bash
ruff check . && ruff format --check . && mypy src && pytest
```

| 门禁 | 命令 | 状态 |
|---|---|---|
| Lint | `ruff check .` | 必须零告警 |
| Format | `ruff format --check .` | 必须一致 |
| Typecheck | `mypy src` | 必须零错误 |
| Test | `pytest` | 必须全绿 |

> 对齐 Octop 工程规范〔§15〕：`ruff` line-length 100、select `E,F,W,I,B,UP,SIM,C4`、ignore E501；`mypy strict=true`；`pytest` `testpaths=tests`、`asyncio_mode=auto`、markers `live/slow/postgresql`；CI 在 `pull_request` 触发，job = quality(py3.12) / test-windows / live-tests〔§15〕。**外贸伴的 CI 必须包含 Windows job**（NFR-07 要求 Windows 支持，且 Windows 路径/编码问题高发）。
> 依赖门禁：CI 增加 **import-linter** 检查 §1 的禁止反向 import 规则〔外贸伴决策〕。

### 8.5 测试写法约定

| 约定 | 说明 |
|---|---|
| 隔离 | 每个测试用**独立临时数据目录**（`tmp_path`），**禁止**依赖真实 `~/.waimaoban/` |
| 确定性 | 禁止 `sleep` 依赖；用 `FakeProvider` / `FakeEmbedder` / 可注入时钟（v1 `CronService(clock=...)` 已支持〔`src/waimaoban/cron/scheduler.py:53`〕） |
| 中文断言 | 断言用户可见文案时**断言具体中文串**，不只断言"非空" |
| 审计断言 | 所有拒绝/超时路径**必须**同时断言 `audit_log` 有记录 |
| 命名 | `test_<行为>_<条件>_<预期>`，测试函数名用中文或英文均可，但行为描述必须清晰 |

---

## 9. 外部依赖边界（新增章节）

### 9.1 明确**不引入**的外部依赖

| 依赖 | Octop 用它做什么 | 外贸伴**不引入**的理由 |
|---|---|---|
| **`octop-harness`** | Agent 运行时（LangGraph / deepagents 图循环）〔§0 `pyproject.toml:24-27`〕 | 核心安全逻辑（system prompt 拼接顺序、护栏、PII、审批）全在包内〔§0〕，**无法本地审计**；安全行为随依赖版本漂移；直接依赖会把架构绑死在它的 API 上〔§0 决策表〕 |
| **`octop-memory`** | 记忆系统〔§0 `pyproject.toml:40`〕 | 记忆召回算法不可见、不可调；外贸伴需要按专家隔离 + 中文检索可控 |
| **`octop-gateway`** | IM 通道传输层（含 `BaseChannel` / `ChannelManager` / `InboundMessage`）〔§0；§5〕 | 通道抽象必须自研，才能实现**微信 adapter 独立可下线**与**租约**语义（Octop 的租约在 `infra/db/lease.py`，但通道基类在外部包，二者耦合） |
| **`octop-browser`** | CDP 浏览器自动化〔§0〕 | PRD §7 **明确不做**浏览器自动化；一期无需求，引入即增加攻击面 |
| **LangGraph / deepagents** | 图循环框架 | 与 `octop-harness` 同源问题；且我们的工具循环需求明确（≤40 连击、审批挂起恢复、fail-closed），自研 300 行即可覆盖并**可审计、可测试**〔§1.1〕 |

### 9.2 核心理由：核心安全逻辑必须自研入库

| # | 理由 | 具体含义 |
|---|---|---|
| R-A | **可审计** | 护栏匹配引擎、审批状态机、PII 脱敏、路径防护的每一行代码都在本仓库 `src/waimaoban/security/`，任何人可读可改可测 |
| R-B | **可升级** | 依赖升级不会**静默改变安全行为**——Octop 的护栏默认 `mode="warn"`、PII"只存不执行"（坑 #4）、解密失败静默返回密文（坑 #15）都可能随外部包版本变化而漂移 |
| R-C | **fail-closed 可保证** | 默认 block、审批超时 = 拒绝、重启后未决审批 = 过期——这些**默认值**在外部包里就改不了（§11.1、§3.4） |
| R-D | **数据主权** | NFR-04 要求数据不出本机；外部包可能引入遥测或额外网络出口，不可控 |
| R-E | **单进程可运维** | 决策 D7 + NFR-06（单人可维护）；少一个"黑盒运行时"就少一个排障盲区 |
| R-F | **许可与供应链** | 减少供应链面；外贸伴交付给企业客户时，依赖树越简单越好过审 |

### 9.3 我们**采用**的（Octop 架构思想）

| 采纳项 | 形式 |
|---|---|
| 统一消息管线 + 单进程装配 | 自研（§1、§2） |
| 三层存储 | 自研（§3） |
| 工具注册表 + 总线 + 审批门控 | 自研（§1、§4.3） |
| `BaseChannel` 方法集 | 自研等价抽象（§16.1） |
| 5 分片安全策略模型 | 自研，字段对齐 Octop（§11.1） |
| `DatabasePool` Protocol + 占位符改写 | 自研（§8） |
| 租约三常量与条件 UPDATE 抢占 | 自研（§12） |

> **采纳的是"行为与结构"，不是"代码"**——这是本项目的基本纪律。

### 9.4 如果未来要引入，必须先解决的风险

引入任一被禁依赖前，**必须**逐条书面解决下列问题，并在 PR 中给出结论：

| # | 必须先解决的风险 | 验收方式 |
|---|---|---|
| 1 | **安全行为漂移**：外部包升级会不会把护栏从 block 改成 warn、把审批从落库改成内存？ | 锁定精确版本 + 依赖升级 PR 强制跑安全回归用例 + 关键默认值断言测试 |
| 2 | **可审计性缺口**：安全逻辑不在本仓库 → 无法本地 code review | 提供外部包源码审计报告，或改用可 vendoring 的实现 |
| 3 | **fail-closed 破坏**：外部包异常路径是否可能"放行"？ | 穷举异常注入测试（F-01~F-20 全绿） |
| 4 | **审批与重启语义**：pending 是否仍落库、是否仍用 UUID、槽位唯一性是否一致 | 集成测试：建审批 → 重启 → 审批仍在 |
| 5 | **上下文拼接顺序变化**：system prompt 最终顺序不可见 → 记忆/KB/技能注入位置可能变，影响 prompt 注入安全 | 快照测试：固定输入 → 断言最终 prompt 结构 |
| 6 | **护栏引擎不可控**：规则 schema 与匹配实现分离 → DB 规则与实际生效规则可能不一致 | 一致性测试：DB 规则集 → 逐条断言命中结果 |
| 7 | **供应链与网络出口**：是否引入遥测 / 额外 HTTP 调用 / 预编译二进制 | 依赖审计 + 出网白名单检查 + 离线环境安装演练 |
| 8 | **许可合规**：MIT 之外的条款、商用限制 | 法务确认 + LICENSE 清单 |
| 9 | **升级节奏冲突**：外部包要求 Python/依赖版本与本项目冲突 | CI 矩阵验证（py3.12 + Windows + Linux） |
| 10 | **文档一致性**：引入后本文档的所有〔外贸伴决策〕标注项会失效，需逐条复核 | 逐条复核清单 + CHANGELOG 记录每项"由外部包提供 / 仍自研" |

### 9.5 变更本节的流程

1. 提出变更 → 更新本节表格与 §9.4 验收清单；
2. 同步更新 `docs/技术方案.md` §1.1、§9（依赖与边界）与 `cursor-rules/10-backend.mdc`；
3. 走正常 PR + 全量 CI；
4. **禁止**在单个功能 PR 里夹带依赖引入——依赖引入必须是独立 PR。

---

## 附录：契约速查（Cursor 自检清单）

每次提交前逐条自查：

- [ ] 没有反向 import（§1.2）
- [ ] 跨模块只用 `__init__.py` 导出的公开接口（§1.2 规则 1.2）
- [ ] 没有在业务模块里自建 DB / 通道连接（§1.2 规则 1.3）
- [ ] 没有裸 `HTTPException`（§4.2）
- [ ] 所有用户可见文案是简体中文，且经过 `error_to_message` 或文案表（§4.4、§6.1）
- [ ] 所有安全路径都是 fail-closed，并写了审计（§4.3）
- [ ] 阻塞工作已 `to_thread` 或移到子进程（§2.2）
- [ ] schema 变更写了成对迁移 + 幂等助手（§7.2）
- [ ] 测试用 `FakeProvider` / `FakeEmbedder`，没调真实云 API（§8.2）
- [ ] 新增了对应的单元测试；核心路径变更补了集成测试（§8.3）
- [ ] 没引入被禁依赖（§9.1）
- [ ] 没改事件名 / 关闭码 / 错误码 / 权限键 / 配置键（§7.3）
- [ ] `ruff check .` / `mypy src` / `pytest` 全绿（§8.4）
