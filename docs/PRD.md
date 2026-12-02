# 外贸伴（WaiMaoBan）PRD —— 本地私有化外贸 AI 工作台

> 版本：v2.0 | 日期：2026-11-25 | 作者：Michael（张子乐）
> 定位一句话：跑在自己电脑上的"外贸版 WorkBuddy"——多用户、多专家、技能、连接器、知识库、IM 通道、定时任务，内置单证审核/客户跟进/报价汇率等外贸专家，一个进程，**客户资料与单证数据不出门**。
> 技术基线：v2.0 起，本文档所有**技术性描述**一律以 `docs/参考-Octop源码实证.md`（Octop v1.0.3b7 源码实证研究笔记，17 节）为唯一依据；v1.1 中基于 README/公开资料的推断已在 §9 逐条修正。凡本轮无源码依据的参数一律写「待确认」，不臆造。

## 1. 背景

- **行业痛点**：外贸业务数据高度敏感——客户资料、报价底线、单证、信用证、往来邮件，全部在云端 SaaS（小满 OKKI、孚盟等）手里；约 40% 外贸 B2B 企业数字化程度不足，中小企业对"开箱即用 + 数据自主"的需求长期没有被同时满足（详见 docs/business/市场调研报告.md）。
- **AI 供给错位**：现有 AI 外贸工具全部是云 SaaS 形态，按席位年费 2 万–3 万元起，且数据在厂商云上；没有任何一家提供"本地部署 + 可自定义专家 + 数据不出厂"的选择。
- **技术可行性**：Octop（github.com/TencentCloud/Octop）验证了"自托管多用户多智能体助手"的完整形态；本项目参考其架构思想（单进程 + 控制面数据库 + 统一处理管线），在其之上叠加外贸垂直场景（内置专家、单证技能、贸易知识库）。
- 本项目由 Michael 使用 Cursor 自行开发。
- 目标用户：外贸 SOHO / 中小外贸公司（1–20 人）/ 数据敏感的工贸一体工厂；每人拥有隔离的专家、记忆与文件。
- **v2.0 技术基线说明（新增）**：Octop 的 Agent 循环、system prompt 拼接、记忆召回、护栏匹配、PII 脱敏等核心能力**不在仓库内，而在外部 PyPI 包**（`octop-harness` / `octop-memory` / `octop-gateway`），且 Octop 自身存在 20 条已知缺陷（护栏默认只告警、HITL 审批单只存内存且 pending_id 仅 16 bit、JWT 密钥文档与实现不一致、解密失败静默回退等，见实证 §16）。外贸伴 v2 的原则是：**参考 Octop 的形态与数据模型，安全与记忆逻辑自研入库**，不把安全行为外包给会随依赖版本漂移的 pip 包。

## 2. 已锁定决策（这些是我的建议，已确认；如需推翻请在开发前提出）

| # | 决策 | 结论 | 理由 | 后果 |
|---|------|------|------|------|
| D1 | 用户范围 | 对齐 Octop 全功能，多用户从第一版就做 | 小团队共用一个实例，JWT 隔离一次做对 | 开发量比单用户大，但避免后期重构 |
| D2 | 模型接入 | 云端 API 为主（OpenAI 兼容协议），本地 Ollama 为第二后端 | 云 API 质量高、零显卡门槛；统一 Provider 接口随时切换 | 调用费用由模型服务商计；本地模型质量受限 |
| D3 | 交互通道 | Web 控制台 + 微信 + Telegram | Web 做控制面，IM 做日常入口 | 微信为非官方协议接入，有封号风险（见 NFR/风险） |
| D4 | 技术栈 | Python 3.12 + FastAPI + SQLite(WAL) + React 18/Vite/AntD | 可直接对照 Octop 源码学习；单人可维护 | 需要同时写前后端；数据层方言分 SQLite/PG 两套迁移脚本 |
| D5 | 产品名 | 外贸伴（WaiMaoBan） | 垂直定位清晰：外贸人的 AI 工作伙伴；全中文界面 | 不满意可全局替换，需同步改配置 |
| D6 | 数据目录 | `~/.waimaoban/`（SQLite/文件/密钥/工作区全部在此） | "数据不出门"是本产品对外贸客户的核心卖点 | 备份=备份一个目录；**v2 修正**：JWT 密钥与连接器凭据不再放 `secrets/` 目录，而是进控制面库 `secrets` 表（见 FR-06/FR-18），备份仍以整目录为准 |
| D7 | 进程模型 | 单进程，重启后从数据库重建全部状态 | 无 Redis/无消息队列，20 人内团队规模足够 | 高并发场景不适用（本产品不做）；v2 补租约机制，使单进程部署在多实例/多 worker 下也不重复执行（FR-16） |
| **D8** | **聊天通道** | **WebSocket 为聊天主通道；SSE 仅用于"审批恢复"与"轨迹事件流"两处** | Octop 实证：`api/routers/chat/ws.py:54` 是聊天主通道，SSE 只剩 `POST /api/agents/{id}/chat/hitl/resume` 与 `GET /api/agents/{id}/threads/{thread_id}/trajectory/stream` 两个用途（实证 §4） | 前后端契约变更：前端需实现 WebSocket 连接/心跳（`ping`/`pong`）/断线重连；WS 鉴权 token 走 query 参数，失败关闭码 4001、越权 4003、未就绪 1011；API.md 与 dashboard 需同步重写 |
| **D9** | **审批单** | **持久化到数据库 `approvals` 表，`pending_id` 用 UUID** | Octop 的 HITL pending 存**进程内存**（`infra/gateway/hitl/store.py:68`，TTL 1800s），且 `pending_id` 仅 `secrets.token_hex(2)`（16 bit），**进程重启即全部丢失**（实证 §6、坑 18） | 需新增 `approvals` 表与四态状态机（pending/approved/rejected/expired）+ 槽位唯一性（session_key + thread_id + expert_id）+ 恢复逻辑；审批等待超时时长需与 CONTRACT 对齐（**待确认**：Octop 现值 1800 秒，既有 CONTRACT.md 写 5 分钟） |
| **D10** | **数据隔离** | **用 `ScopedRepo` 包装器实现（构造时绑定 owner_id，查询/更新自动加条件）** | Octop 的隔离靠 repo 方法手写 `WHERE user_id = ?`（`repos/agents.py:192`、`repos/knowledge.py:188`），**没有统一拦截层**，API 层又有第二套共享助手（`api/common/agent.py`），三层逻辑易漏（实证 §2「权限模型：三层」） | DB repo 层新增 `ScopedRepo` 包装器与 owner 绑定；API 层不再手写 owner 判定，只调用统一的"可见性"助手（如 `expert_visible_to()`）；越权一律走统一错误 envelope |

## 3. 用户故事

- US-01 作为外贸业务员，我用浏览器打开控制台，登录后与自己的专家对话，同事看不到我的客户沟通记录。
- US-02 作为管理员，我在「专家」页创建一个"单证审核专家"，选人设模板、绑定模型、写 system prompt，保存后立即可用。
- US-03 作为外贸业务员，我把信用证、发票、装箱单丢给单证专家，它按"信用证—发票—提单"勾稽比对，输出差异清单（金额、毛净重、日期倒签等）。
- US-04 作为用户，我把公司产品目录、退换货政策、付款条款丢进知识库，问"这个型号 FOB 上海最低多少"，回答带引用出处且不越过报价底线。
- US-05 作为用户，我给专家装一个"汇率监控"技能（SKILL.md），每天早上 8 点定时把美元/人民币中间价波动推送到微信。
- US-06 作为用户，我用大白话创建定时任务："每周五下午 5 点汇总我本周的询盘跟进情况"，到点专家主动找我。
- US-07 作为老板，我在「用户」页给业务员开账号、分配专家；业务员离职后我删账号，客户资料仍留在公司本地数据库里。
- US-08 作为用户，专家要执行 shell 命令/群发消息等敏感操作时，我先在 Web 里点批准才执行。
- US-09 作为用户，我在设置里把模型从 DeepSeek 切到本地 Ollama，报价等核心数据完全不经外网。
- US-10 作为管理员，重启服务后所有用户、专家、会话、定时任务自动恢复，不需要手工重建。
- **US-11（v2.0 新增）** 作为外贸部门主管，我建一个"跟单组"用户组，把公司统一的产品报价知识库和"单证审核专家"授权给全组；组员看不到彼此的私人会话，但都能用这两样共享资源。
- **US-12（v2.2 新增）** 作为外贸业务员，我给一个德国客户写开发信，系统按客户所在时区安排发送时机、自动套用德语敬语模板，并在发出前提示我"标题过于促销、退信风险高"。
- **US-13（v2.2 新增）** 作为外贸业务员，平台来了一封询盘，系统自动判定这是"套样品"类型并附理由，我不用回复；真实询盘则生成背调简报和澄清问题清单，24 小时内没处理会提醒我。
- **US-14（v2.2 新增）** 作为跟单员，订单到"尾款到账"节点时系统提醒我；我想先放提单，系统拦住并要求确认尾款已到账（货权红线）。
- **US-12（v2.0 新增）** 作为管理员，我在「连接器」页把企业邮箱、汇率 API 的凭据交给系统托管；系统用密钥加密入库并支持一键轮换，我从不需要把密码抄进配置文件，也永远看不到明文。

## 4. 功能需求

> 编号 FR-xx 全项目通用，实施计划与 Cursor 提示词均引用此编号。v2.0 新增 FR-16 / FR-17 / FR-18。

### 4.0 总体架构（v2.0）

```mermaid
graph TB
    subgraph 入口层
        W[Web 控制台 React/Vite]
        T[Telegram Bot 官方 API]
        C[微信适配器 独立插件目录]
        J[定时任务 APScheduler]
        A[CLI waimaoban init/run/backup]
    end
    subgraph 外贸伴主进程 单进程
        P[Processor 统一消息管线]
        RT[AgentRuntime 每专家一个<br/>build_agent_config 单一注入点]
        LL[LLMRunner<br/>openai_compatible / ollama]
        SK[SkillRegistry SKILL.md 加载器]
        KB[KnowledgeService RAG<br/>search_knowledge 工具触发]
        ME[MemoryService 三层记忆]
        TL[ToolBus 工具总线<br/>护栏默认 block + 审批门控]
        MC[MCP 客户端 / 连接器凭据 Fernet]
        CM[ChannelManager 通道归一化]
        API[FastAPI 层 JWT<br/>WebSocket 主通道 + SSE 辅助]
        LZ[LeaseService 租约 90/30/25<br/>cron 与通道共用]
        DB[(控制面库 SQLite WAL / PG)]
        FS[(~/.waimaoban<br/>工作区 / 技能 / 知识索引 / checkpoint / 记忆库)]
    end
    W --> API
    T --> CM
    C --> CM
    CM --> P
    J --> P
    A --> API
    API --> P
    P --> RT
    RT --> LL & SK & KB & ME
    RT --> TL --> MC
    CM --> LZ
    J --> LZ
    API & P & RT & LZ --> DB
    RT --> FS
    KB --> FS
    ME --> FS
```

### FR-01 配置与数据目录
- `~/.waimaoban/` 结构：`config.json`（进程配置）、控制面库文件（SQLite 默认；PG 部署时为外部 DSN）、`agents/<expert_id>/`（每专家工作区：SOUL.md、技能、文件、checkpoint 与记忆库）、`knowledge/`（知识索引）、`logs/`。
- 配置优先级：**env > `config.json` > 代码默认**（Octop `src/octop/config.py:load_config` 同款策略）；环境变量前缀 `WAIMAOBAN_*`。
- `config.json` 写回必须**原子写且不丢未知键**（Octop `infra/app_config.py:save_structured_config` 的做法）；展示配置时敏感字段只回布尔标记（如 `has_database_password`），不回明文。
- 首次运行 `waimaoban init` 走设置向导（建管理员、选模型）；`init` 幂等判断不能只看 SQLite 文件是否存在（Octop 坑 12）。
- v2 修正：`secrets/` 目录**不再用于存放 JWT 密钥**（Octop 文档与实现不一致，坑 1）；敏感值统一进控制面库 `secrets` 表（见 FR-06/FR-18）。

### FR-02 LLM Provider 层
- 统一 `LLMRunner` 接口：`call(expert, messages, tools) -> LLMResponse`。
- Provider 实现：`openai_compatible`（DeepSeek/GLM/Kimi/通义等，BASE_URL+KEY 可配）、`ollama`（本地）。多模型登记于模型表，专家绑定其中之一。
- 支持流式输出（WebSocket 透传到 Web）与工具调用（function calling）协议归一化。
- **Token 预算（v2.0 新增）**：单次请求最大输入 token 上限默认 **128000**；超限即在进入模型前裁剪。
- **自动压缩策略（v2.0 新增）**：当上下文占用达到触发阈值 **0.85** 时启动压缩，保留最近 **0.10** 的对话原文，裁剪额度 **8000 token**；压缩结果写入对话 checkpoint，历史不被删除。
  - 依据：Octop `settings/runtime_limits.py:200 CONFIGURABLE_MAX_INPUT_TOKENS`、`settings/compaction.py:24-27`（trigger 0.85 / keep 0.10 / trim 8000）。
- **工具调用连击上限（v2.0 新增）**：同名同参工具连续调用超过 **40** 次即中止本轮，向模型回注一条错误工具消息并结束该轮，防止死循环。
  - 依据：Octop `runtime_limits.py:49,158,170` `ConsecutiveToolCallMiddleware(limit=40)`、`middleware/consecutive_tool_call.py:39`。
- **工具重试（v2.0 新增）**：工具调用失败最多重试 **5** 次；5 次仍失败则**继续本轮**（把失败作为工具结果回灌模型），不得静默丢弃。
  - 依据：Octop `runtime_limits.py:183-191` `ToolRetryMiddleware(max_retries=5, on_failure="continue")`。

### FR-03 专家（Expert）体系
- 每用户可建多个专家；每个专家拥有：人设（SOUL.md，模板可选）、绑定的模型、独立工作区目录、记忆、通道绑定、定时任务、知识库绑定、MCP 绑定。
- 人设模板库内置 ≥6 个（通用助手/单证审核员/跟单员/商务邮件秘书/市场分析师/程序员），MBTI 16 型人格作为可选参数（Octop `persona/loader.py:56 render()` / `:3068 apply_persona_mbti()`）。
- 专家可共享：管理员或属主可把某专家标记为 `shared` 发布给同实例其他用户（只读副本）；共享与用户组授权规则见 FR-17。
- 专家配置注入必须收敛到**单一函数**（外贸伴命名 `build_agent_config()`），一次性汇总 tools / skills / knowledge / memory / system prompt，避免散点注入。
  - 依据：Octop `infra/agents/manager.py:4450 _build_harness_config()`（实证 §1 标注为"新人第一份该读的文件"）。

### FR-04 会话与对话
- 会话按专家组织，消息持久化；支持流式回复、停止生成、历史回看与搜索。
- 每次回复前组装上下文：人设 + 最近对话（滑动窗口）+ 检索到的记忆 + 可用技能清单；**知识库默认不自动注入**（见 FR-09，由模型主动调工具）。
- **聊天主通道 = WebSocket（v2.0 变更）**：`WS /api/agents/{expert_id}/chat/ws?token=<jwt>`；token 走 query 参数；鉴权失败关闭码 `4001`、越权 `4003`、服务未就绪 `1011`。
  - 客户端 → 服务端事件：`user_turn` / `ping` / `subscribe` / `cancel` / `steer_remove`。
  - 服务端 → 客户端事件：`pong` / `turn.started` / `turn.resumed` / `turn.ended` / `steer.ack` / `steer.queued` / `steer.drained` / `steer.discarded` / `steer.removed` / `steer.rejected` / `steer.queue_snapshot` / `error` / `done`。
- **SSE 仅两处辅助（v2.0 变更）**：
  1. `POST /api/agents/{id}/chat/hitl/resume` —— 审批恢复，一次性续跑；
  2. `GET /api/agents/{id}/threads/{thread_id}/trajectory/stream` —— 轨迹事件流，支持 `after_seq` / `Last-Event-ID` 续传。
  - SSE 帧格式：`event: chunk\ndata: {json}\n\n`；终止帧 `{"type":"done"}` / `{"type":"error"}` / `{"type":"done","hitl_paused":true}`。
- **轨迹事件表（v2.0 新增）**：`trajectory_events` 表记录每一次对话轮次的轨迹（`event_id` 唯一、`agent_id`、`thread_id`、`seq`、`ts`、`kind`、`turn_id`、`is_error`、`summary`、`payload_json`），用于审计与断线续传。
  - 依据：Octop `trajectory_events` 表结构（实证 §2 关键表）。

### FR-05 记忆系统（v2.0 改为三层存储）
- **三层存储架构（ADR-002 同款）**：

```mermaid
graph LR
    L1["Layer 1 控制面<br/>SQLite / PG<br/>用户 / 专家配置 / 会话索引 / 连接器 / cron"]
    L2["Layer 2 对话 checkpoint 库<br/>{workspace}/checkpoints.sqlite<br/>对话消息正文"]
    L3["Layer 3 长期记忆库<br/>SQLite: {workspace}/memory.sqlite<br/>PG: 同一 DSN + 每专家独立 schema"]
    L1 --> L2 --> L3
```

| 层 | 位置 | 内容 |
|---|---|---|
| Layer 1 控制面 | SQLite / PostgreSQL | 用户、专家配置、会话索引、连接器、cron |
| Layer 2 对话 checkpoint 库 | `{workspace}/checkpoints.sqlite` | 对话 checkpoint（消息正文） |
| Layer 3 长期记忆库 | SQLite：`{workspace}/memory.sqlite`；PG：同 DSN + 每专家独立 schema | 长期记忆 |

- **长期记忆不存控制面表**（v2.0 明确）：控制面库**不建** `memories` 表；记忆写入 Layer 3 独立库，PG 部署下每个专家一个独立 schema，互不干扰、便于整体导出迁移。
  - 依据：Octop ADR-002（实证 §2「三层存储架构——最重要的设计决策」）。
- 技能**不是数据库表**：技能是文件系统（`{workspace}/skills/<slug>/SKILL.md`），控制面只存技能包元数据。
- 专家可自主调用 `memory_write` / `memory_search` 工具；长期记忆召回以**可开关**方式注入上下文（Octop `memory_recall_inject_enabled`），默认开、可关。
- 记忆随专家工作区导出迁移（导出为 JSONL）。

### FR-06 多用户与鉴权（v2.0 加固）
- JWT 登录，admin/user 两角色；用户隔离：会话、专家（未共享的）、记忆、文件。
- **密码哈希 = Argon2id**（v2.0 变更，原 bcrypt）。策略：≥8 位、含字母 + 数字、命中常见口令 denylist（14 条）、不得等于旧密码。
  - 依据：Octop `infra/users/password.py:10 argon2.PasswordHasher()`、`:48 validate_password_policy`。
- **JWT 密钥存数据库 `secrets` 表**（v2.0 变更，原设计存 `secrets/` 文件）。首次启动用 `os.urandom(32)` 生成后入库；密钥表字段 `k`(PK) / `v`(BLOB) / `created_at` / `rotated_at`。
  - 依据：Octop `infra/server.py:856 _ensure_jwt_secret()`、`api/deps.py:116`（坑 1：文档说在 `~/.octop/secrets/jwt_secret`，实际该目录不存在）。
- **Fernet 按用途分多把密钥**（v2.0 变更）：用途键至少含 `jwt` / `connector` / `bridge` / `sso` / `storage` / `provider` / `voice` / `settings` / `mfa_fernet`；密钥本体同样存 `secrets` 表，进程内缓存复用。
  - 依据：Octop `infra/crypto/fernet.py`（AES-128-CBC + HMAC-SHA256，按用途分钥）。
- **JWT 载荷与校验**：HS256，`purpose` 必填（access / mfa / reauth），**缺失即拒绝（fail-closed）**；剩余寿命不足 TTL 的 2/3 时在响应头下发续期 token（外贸伴头名 `X-WaiMaoBan-Access-Token`）。
- **Token 版本号机制（v2.0 新增）**：token 内携带 `password_version` / `mfa_version`，必须与数据库当前值一致，否则全部失效——改密码即全量失效旧 token。
  - 依据：Octop `api/deps.py:141-156`。
- **登录锁定（v2.0 新增）**：连续失败 **5** 次锁定 **900 秒**；锁定期间返回 HTTP **429**（不是 423）。
  - 依据：Octop `infra/errors.py:200`（坑 20：实现 429 与文档 423 不一致）。
- **权限键白名单**：权限键集中登记（如 `security_hitl` / `security_pii` / `security_tool_guard` 等），引用未登记的权限键**立即抛错**，防止拼写错误静默放权。
  - 依据：Octop `infra/users/permissions.py:56 PERMISSIONS`、`api/deps.py:226 require_permission()`。
- `waimaoban init` 建管理员；admin 可增删用户、重置密码；admin 可用 `as_user` 代理身份访问用户视角（代理动作全量审计）。
  - 依据：Octop `api/common/agent.py:57`（as_user 仅管理员可用）。

### FR-07 Web 控制台
- 页面：聊天、专家管理、知识库、技能、通道、定时任务、用户管理、设置、安全策略面板。
- 全部界面文案为简体中文（含错误提示、placeholder、aria-label）。
- 聊天页支持 WebSocket 流式渲染、Markdown、引用标注（知识库来源）、审批卡片（批准/拒绝）。
- 前端统一解析后端错误信封 `{"error":{"code","message","details"}}`（v2.0 变更，见 FR-13 与 §9）。

### FR-08 技能系统
- 技能 = 文件夹（`SKILL.md` + 资源文件），从目录/zip 安装；兼容 OpenClaw 式结构。
- 技能注入方式：SKILL.md 的指令进入专家 system prompt；**技能本身不注册工具**，可调用工具来自内置工具集 + 插件 + 连接器/MCP。
  - 依据：Octop 实证 §7「技能本身不注册工具」。
- **SKILL.md frontmatter 字段（v2.0 变更）**：采用 `name` / `description` / `metadata.octop.*`（`emoji`、`icon_url`、`label{zh,en}`、`summary{zh,en}`、`source`、`display_name`、`requires`）与顶层 `removed`；解析器去 BOM，frontmatter **不必在首行**（允许前置空行/HTML 注释），YAML 解析失败视为无 frontmatter。
  - 依据：Octop `infra/utils/frontmatter.py:78 parse_frontmatter()`、`:12`、`:23`。
- **安装安全（v2.0 新增）**：落地路径 `skills/<slug>/SKILL.md`；slug 禁空、禁以 `.` 开头、禁含 `/` `\`；文件路径禁空、禁 `\x00`、禁反斜杠、禁绝对路径、禁 `..`、禁 Windows 盘符；读取目录时**禁符号链接**；单包上限 2000 文件 / 64 MiB。
  - 依据：Octop `infra/skills/skill_packages.py:103 resolve_skill_package`、`:38`、`:51`、`:141`。

### FR-09 知识库 RAG（v2.0 检索方式与向量后端变更）
- **默认工具触发式检索（v2.0 变更）**：知识库内容**默认不自动注入**上下文，由模型主动调用 `search_knowledge(query, k=8)` 工具（`k` 取值范围 1–20）；工具描述按轮动态改写并列出当前可用知识库；专家未绑定知识库时该工具**不注册**。
  - 另提供**可选开关**：管理员可对单个专家开启"自动注入"（把检索结果直接拼进上下文），默认关闭。
  - 依据：Octop `infra/knowledge/tools.py:98 build_knowledge_tools()`、`:36`、`:101-119`；实证 §1「知识库非自动注入」。
- **分块策略（v2.0 变更）**：默认 **800 字符 / overlap 120** 的固定字符窗口（非语义、非 token）；**外贸合同类长文档按段落切分**（条款编号段落不跨窗口切断），作为外贸垂直特化规则。
  - 依据：Octop `infra/knowledge/chunk.py:6 chunk_text(text, *, size=800, overlap=120)`。
- **Embedding 后端（v2.0 变更）**：**本地 ONNX 为默认**（数据不出门），远程 embedding API 为可选后端；远程批量上限 20 条，按返回的 `index` 重排并校验重复/缺失。
  - 依据：Octop `infra/knowledge/embed.py:17`（backend = onnx 默认 / remote 可选，`_KNOWLEDGE_EMBEDDING_BATCH_LIMIT = 20`）。
- **摄取**：PDF / Word / Markdown / TXT 及表格类文档 → 解析 → 分块 → 向量化 → 入库；图片类走 OCR；编码兼容 utf-8-sig 与 gb18030。
  - 依据：Octop `infra/knowledge/parse.py:32 parse_document()`、`:18`、`:49`、`:56`、`:74`、`:81`。
- **检索与溯源**：默认取 k = 8 条、上下文字符预算 6000；仅检索 `status == "ready"` 且非目录的文档；回答必须附来源文档与段落引用；无命中时明确回复"知识库中没有相关内容"。
  - 依据：Octop `infra/knowledge/retrieve.py:25-26`、`:110-114`。
- 知识库可在同实例内共享（见 FR-17）；检索权限按"可见知识库集合"过滤，管理员可见全部。

### FR-10 MCP 与连接器
- 内置工具：网页搜索（可选配置）、文件读写（限专家工作区）、shell（护栏管控）。
- MCP 客户端：可配置 stdio/SSE 的 MCP Server，将其工具挂到指定专家。
- **连接器凭据（v2.0 新增要求）**：连接器凭据一律 Fernet 加密后存 `connectors.credential_blob`（BLOB），密文密钥存 `secrets` 表；表字段另含 `credential_expires_at`、`status`、`shared`、`config_json`。
  - 依据：Octop `connectors` 表结构与 `infra/crypto/fernet.py`。
- **解密失败必须硬失败（v2.0 明确禁止项）**：Fernet 解密失败（`InvalidToken`）必须抛错并提示"凭据无法解密，请重新授权"，**严禁回退返回存储原值**（Octop 的 `fernet.py:73-80 open_text()` 静默返回密文原文，坑 15）。
- OAuth 类连接器需实现：一次性消费的 `state`、PKCE、access token 自动刷新（详见 FR-18）。

### FR-11 IM 通道
- Telegram：官方 Bot API（长轮询），绑定专家后双向对话。
- 微信：基于开源协议库接入（警告：非官方接口存在封号风险，仅自用小流量）；绑定专家后双向对话；**微信以独立适配器插件形态接入，主仓库零改动**（准入方式：插件注册通道种类，主仓库只提供注册入口）。
  - 依据：Octop `docs/plugin-channels.md:5,11` 与插件通道注册流程（实证 §5）。
- 消息统一归一化为内部 `InboundMessage`（含 `channel_id` / `channel_type` / `channel_session_id` / `channel_subject` / `content` 列表 / `tenant_id` / `timestamp` / `text` / `metadata`）后进主处理管线，回复原路返回。
- **会话键规则**：`metadata["session_key"]` 优先；否则用 `channel_id/chat_id/topic_id` 三段式（Telegram topic 隔离，`quote(safe="")` 转义）；IM 平台身份需显式映射到 `users.id`（平台 ID ≠ 本地用户 ID）。
  - 依据：Octop `infra/gateway/process/message_keys.py:158`、`:112`。
- **通道租约（v2.0 新增，详见 FR-16）**：通道级运行租约防止多实例重复消费同一通道消息。
- **审批交互（v2.0 明确）**：Telegram 侧把待审批动作渲染成原生按钮；按钮点击后**二次校验**（拒绝原因枚举：`owner_changed` / `thread_rebound` / `model_unavailable` / `pending_expired_or_resolved` / `question_index_changed` / `user_mismatch`）；群聊场景放宽 thread 严格校验。
  - 依据：Octop `channels/telegram_bridge.py:170`、`:221`、`:290`、`:340`。
- **限流**：单 chat 1 req/s；发送前**不**先发 typing 提示（Octop 刻意如此，避免提示本身拖慢响应）。
  - 依据：Octop `channels/telegram_bridge.py:243-244`。

### FR-12 定时任务
- APScheduler `AsyncIOScheduler` 持久化调度，默认时区 `Asia/Shanghai`；任务绑定专家 + trigger + 提示词。
- **Trigger 语法**：`interval:<秒>`（须 > 0）/ `cron:<Unix 5 字段，0=周日>` / `date:<ISO>`；周期任务 misfire 宽限 60s，一次性任务宽限 24h。
  - 依据：Octop `infra/cron/trigger.py:77 build_trigger()`、`:34`、`:17-19`。
- 持久化于 `cron_jobs` 表；进程启动时从库重建调度任务，并每 25s+随机 0–5s 对账一次；支持热重建（备份恢复后不重启即可）。
  - 依据：Octop `infra/cron/manager.py:138`、`:162`。
- Web 提供自然语言建任务（LLM 解析为 trigger，解析结果返回给用户确认后再落地）与可视化列表。
- **cron × HITL（v2.0 明确禁止项）**：定时任务触发的专家运行**不支持人工审批**，一旦需要审批即以明确错误终止该次执行（"定时任务场景不支持人工审批"），不得静默放行、不得挂起等待。
  - 依据：Octop `infra/cron/delivery.py:173-176`。
- **运行租约（v2.0 新增，详见 FR-16）**：任务抢占不到租约即跳过本次执行。

### FR-13 安全与审计（v2.0 加固）
- 工具审批门控：敏感工具（shell、文件删除、外发消息）默认需 Web 确认；**命令类护栏永不自动批准**。
  - 依据：Octop `infra/gateway/hitl/coordinator.py:80`。
- **护栏默认模式 = `block`（fail-closed，v2.0 变更）**：开箱即拦截危险命令，**不得以 `warn` 作为默认**；可配模式为 `block` / `warn` / `require_approval`。
  - 依据：Octop `infra/agents/security/policy_store.py:18 _default_policy()` 的默认值是 `tool_guard={"enabled":True,"mode":"warn"}`，即**只告警不拦截**（坑 2）——这是 Octop 的缺陷，外贸伴必须改。
- **5 个策略分片（v2.0 新增）**：`hitl` / `filesystem` / `pii` / `skill_scan` / `tool_guard`，各自独立权限键（`security_*`），存控制面库 `settings` 表（键 `security_policy`）。
  - 依据：Octop `api/routers/security.py:20-33`。
- **护栏规则模型（v2.0 新增）**：规则字段 `id` / `tools` / `params` / `category` / `severity` / `description` / `remediation` / `patterns` / `exclude_patterns`；按 tool + params 定位，正则匹配 + 排除项。危险命令规则的**真源在数据库**（`settings` 表键 `tool_guard.dangerous_shell_commands`），磁盘缓存文件由数据库 seed 生成，**不得出现 DB 与磁盘双写不一致**。
  - 依据：Octop `api/routers/security.py:111-121`、`infra/agents/security/tool_guard_rules.py:42 ensure_seeded()`（坑 3）。
- **护栏引擎自研入库（v2.0 明确）**：护栏匹配、审批门控、PII 脱敏、记忆召回均为外贸伴自研代码，不作为外部 pip 依赖引入，保证安全行为可本地审计、版本可控。
  - 依据：实证 §0「仓库内不含……SecurityPolicy 定义、护栏正则匹配引擎、PII 脱敏实现」、坑 17。
- **OS 级隔离的硬约束（v2.0 新增）**：真正的 OS 级 jail **仅在 Linux + bubblewrap(bwrap) 下存在**；Windows / macOS 平台**只约束工具可访问路径，不约束进程权限**。
  - **UI 文案与文档一律不得把上述能力称为"沙箱"**（可称"工具路径受限"/"工作区隔离"）；界面须明确提示当前平台实际隔离级别。
  - 依据：Octop `infra/utils/host_dirs.py:102 host_jail_enforced()`、`infra/utils/bwrap.py:159`；Octop 自身代码注释即要求"UI 不得称其为 sandbox"（坑 5）。
- **路径穿越防护（v2.0 新增）**：真实路径归一 + 前缀包含判定；禁名单至少含 `/proc`、`/sys`、`/dev`、`/etc`、`/root`。
  - 依据：Octop `infra/utils/host_dirs.py:191 assert_safe_host_path()`、`:24`。
- **工具实现内直接规避 grep 风险（v2.0 变更）**：检索工具直接在实现里跳过伪文件系统目录（`/proc`、`/sys`、`/dev`）并强制 UTF-8 输出，**不做运行时 monkey-patch**（Octop 的补丁在依赖升级后会静默失效，坑 16）。
- 核心工具集合（`ls` / `read_file` / `glob` / `grep` / `write_todos` / `task` 同义）**不可被禁用**。
  - 依据：Octop `infra/agents/settings/tool_catalog.py` `CRITICAL_TOOLS`。
- 审计日志：所有工具调用记录（谁、何时、什么工具、什么参数、结果、是否被审批），落 `audit_log` 表（`id` / `ts` / `actor` / `action` / `target` / `payload`）。
- **PII 脱敏（v2.0 变更）**：发往云端 API 前按 `pii` 分片规则脱敏（默认开启手机号、身份证号）；**脱敏实现必须自研并入库**，不外置依赖；规则只存不执行视为缺陷（Octop 坑 4）。
- **错误响应统一信封（v2.0 变更）**：所有 API 错误统一为 `{"error":{"code","message","details"}}`；`code` 取自受控错误码枚举；`message` 按请求语言本地化。**禁止**个别端点裸抛 `HTTPException(detail=...)` 造成 `{"detail": ...}` 的不一致形态；鉴权中间件自己也要构造同一信封。
  - 依据：Octop `infra/errors.py:397`、坑 19；`api/routers/chat/routes.py` 裸抛 HTTPException、`api/middleware/jwt_auth.py:64` 自建信封。

### FR-14 打包与部署
- `waimaoban run` 一键启动（uvicorn + 通道 + 调度器同进程）；Windows 与 Linux 支持。
- `waimaoban backup` 打包 `~/.waimaoban/`：产物为单个 **`.tar.gz`**，顶层 `manifest.json` 必须是**第一个 tar member**（便于只读探测内容）；包含配置、控制面库、工作区、技能包、插件、知识索引。
  - 依据：Octop `infra/backup/system_archive.py:52`、`infra/backup/store.py:135 peek_backup_contents()`。
- **恢复默认不覆盖未备份内容**（v2.0 新增）：manifest 读不出时不得默认"全包含"（Octop 坑 10）；恢复需显式确认。
- **密钥策略（v2.0 明确）**：备份恢复**默认轮换 JWT 密钥**并使旧 token 失效（Octop 的"恢复保留 JWT secret"会导致旧 token 仍有效，坑 9 —— 外贸伴改为轮换）。
- Docker Compose 可选提供。

### FR-15 外贸垂直能力包（本产品区别于通用助手的差异点）
> **本条是外贸能力的总纲**，8 大阶段的完整覆盖度对照见 `docs/business/外贸全流程能力蓝图.md`；阶段①②⑤⑦⑧的深度能力分别由 FR-20 / FR-21 / FR-22 承载。

- **内置外贸专家模板**（开箱即用，可改）：
  - 单证审核专家：对信用证/商业发票/装箱单/提单/产地证/保险单做跨单证勾稽比对（金额验算、毛净重一致、日期逻辑、溢短装条款），输出结构化差异清单——参考行业智能审单准确率 92.6% 作为目标下限。
  - 商务邮件秘书：多语言开发信/催款函/索赔函起草，按客户国家文化语境润色（**开发信完整体系见 FR-20**）。
  - 报价助手：基于知识库中的产品成本与报价底线生成报价单，越线需人工确认（走 FR-13 审批门控）。
  - 跟单员 / 询盘处理员 / 客诉处理员（v2.2 新增，对应 FR-21 / FR-22）。
- **内置外贸技能**：汇率监控（每日中间价推送）、HS 编码查询（离线编码表）、贸易术语（Incoterms 2020）速查。
- **贸易知识库预置**：Incoterms、UCP600、常见单证审核要点等公开资料随安装包内置。
- **明确不做**：报关申报对接（单一窗口）、退税核算、物流订舱——属于 ERP/报关软件领域，超出本产品边界。

### FR-20 开发信体系（v2.2 新增，覆盖流程阶段①客户开发）
> 补齐 v2.1 仅"起草"一词的缺口。行业 SOP 指出：开发客户不是"发完开发信就完事"，客户调研与个性化内容才是转化关键。

- **生成与个性化**：基于客户画像（国家/行业/采购规模/关注点）+ 产品知识库生成多语言开发信（英/西/法/德/日/阿等），按目标市场文化语境调整语气与敬语；支持 `{{company}}`/`{{country}}`/`{{pain_point}}` 等占位符与客户背景自动填充；**未填充的占位符不得进入最终稿**（防群发感）。
- **邮件序列**：一次开发可配置 3–5 封跟进序列（首封 → +3 天 → +7 天 → +14 天），每封角度不同（价值点 / 客户案例 / 新品推送 / 最后触达）；同一联系人跨序列**自动去重**，不重复轰炸。
- **发送节奏与合规**：按客户所在时区发送（避开当地凌晨与周末）、单日发送上限、单客户发送频次上限；内置**高风险措辞检查**（`free` / `best price` / `cheapest` / `100% guarantee` / `dear sir/madam` 等高退信表达）并在发送前给出中文提示。
- **效果追踪**：记录发送 / 送达 / 打开 / 点击 / 回复 / 退回；按周生成开发信效果报告（打开率、回复率、退信率）与改进建议（如"首封打开率低于 15%，建议改写标题"）。
- **明确不做**：群发邮件代发、名单购买、邮箱养号、绕过服务商风控——只做**内容质量、个性化与发送节奏管理**，不做群发基础设施（合规红线）。

### FR-21 询盘处理与客户背调（v2.2 新增，覆盖流程阶段②）
> 行业 SOP 明确："收到询盘不要急着报价，先做客户背调，区分询盘类型，过滤套价套样的无效询盘"。v2.1 完全缺失本阶段。

- **多入口归一**：① 邮箱（B2B 平台通知邮件、独立站表单邮件，IMAP 轮询，**只读不改**）② Web 表单 ③ 现有 IM 通道（微信/TG）；所有入口归一为统一的 `Inquiry` 结构（来源、客户标识、正文、附件、时间、语言）。
- **自动分类**：判定 `real_purchase`（真实采购）/ `price_compare`（比价）/ `sample_seeker`（套样）/ `spam`（垃圾）/ `unknown`，输出**判定理由与置信度**；`spam` 默认归档不删除，可配置自动归档规则。
- **客户背调**：基于可接入数据源生成背景简报——公司信息、官网/社媒公开信息、采购线索、目标市场特征、风险提示（新建公司、同名混淆、异常要求）。**数据源不可用时明确标注"该维度数据缺失"，禁止编造**（与 FR-09 同源红线）。
- **建档与分级**：询盘转客户时自动建档（公司/联系人/国家/关注产品/来源/历史）；分级规则可配置，默认按国家意向 + 采购规模 + 响应意愿分 A/B/C/D。
- **响应计时与提醒**：行业通行"24 小时内回复"；超时未响应进入待办并在通道推送提醒（SLA 可配）。首次响应由 Agent 起草，**发送前人工确认**（不得自动外发）。
- **询盘看板**：待处理 / 处理中 / 已报价 / 已成交 / 已流失 五态漏斗，支持按业务员、来源、国家统计。
- **标准响应框架**：按询盘类型给出应答框架（澄清问题清单 → 报价 → 样品 → 下一步），每封附"下一步动作建议"。

### FR-22 跟单履约与售后闭环（v2.2 新增，覆盖流程阶段⑤⑦⑧）
- **订单台账**：以订单为主线的任务台账——订单号、客户、产品、金额、交期、当前阶段、里程碑状态、附件索引。
- **里程碑提醒**：定金到账 → 生产开始 → 首件确认 → 中期巡检 → 尾检 → 验货 → 装柜 → 出运 → 尾款到账 → 放单；每个节点可绑定提醒与检查清单。
- **首件确认与验货**：生成首件确认单与验货通知（含拍照/视频留证要求与常见不合格项清单）。
- **尾款与放单前置检查（fail-closed 红线）**：**未确认尾款到账时，放单 / 电放动作必须被拦截**，走审批门控并留痕——这是行业最常见的货权损失场景。
- **客诉闭环**：登记客诉 → 影响评估（品质/运输/错发/其他）→ 责任判定 → 方案（补发/换货/退款/折让）→ 客户沟通草稿 → 关闭与复盘；全过程留痕。
- **业务归档**：按客户/订单自动归集邮件、报价单、合同、单证、验货报告、收汇凭证，形成**本地可检索档案**（不外传，符合 NFR-04）。

### FR-16 多租户租约与防重（v2.0 新增）
- 目标：即使同一实例被多进程/多实例拉起（多 worker、误开两个进程、主备切换），**cron 任务与 IM 通道都不会被重复执行/重复消费**。
- **租约三常量**：`LEASE_SECONDS = 90`（租期）、`RENEW_SECONDS = 30`（续租间隔）、`RECONCILE_SECONDS = 25`（对账间隔）。
  - 依据：Octop `infra/db/lease.py`。
- **表字段**：
  - `cron_jobs`：`run_lease_owner` / `run_lease_token` / `run_lease_until`；
  - `channels`：`runtime_lease_owner` / `runtime_lease_token` / `runtime_lease_until`（另设 `runtime_generation` 记录世代号）。
  - 字段语义统一为 `*_lease_owner`（持有者实例标识）/ `*_lease_token`（本次租约的随机令牌）/ `*_lease_until`（租约到期时间戳）。
- **抢占方式必须是条件 UPDATE（compare-and-swap）**：仅当 `*_lease_until IS NULL OR *_lease_until < now` 时才写入 owner/token/until，否则抢占失败即跳过。
  - 依据：Octop `db/repos/cron.py:219 claim_run(cron_id, owner, lease_seconds, force)` 条件 UPDATE。
- **执行期续租与丢租约处理**：任务执行期间后台续租；**一旦续租失败（租约丢失）立即取消本次执行**，不得继续写结果。
  - 依据：Octop `infra/cron/manager.py:373 _execute_claimed` 的 `_renew()` 逻辑。
- **落结果校验令牌**：写回执行结果时校验 `*_lease_token` 与持有者一致，不符则拒绝写入并报"任务已在其它实例运行"（`CRON_ALREADY_RUNNING`）。
  - 依据：Octop `db/repos/cron.py:244 renew_run_lease` / `:256 finish_run` / `:277 release_run_lease`、`cron/job.py:79`。
- **通道租约**：通道注册时抢占租约；每 25s±5s 对账，租约过期的通道由存活实例重新接管。
  - 依据：Octop `infra/gateway/gateway.py:837 _safe_register_channel()`、`:804 reconcile_channels()`。
- **对账与热重建**：进程启动时从库重建调度与通道绑定，并按租约状态决定"接管"还是"等待"。

### FR-17 资源共享与用户组（v2.0 新增）
- **共享标记**：专家（`experts.shared`）、知识库（`knowledge_bases.shared`）、连接器（`connectors.shared`）可标记为共享；共享资源对同实例其他用户**只读**。
  - 依据：Octop `agents.is_shared`、`knowledge_bases.shared`、`connectors.shared`。
- **用户组与资源授权表**：`user_group` / `user_group_member` / `resource_group_grant`（资源类型 + 资源 id + 用户组 id + 权限级别）。
  - 依据：Octop 实证 §2「`user_role` / `user_group` / `user_group_member` / `resource_group_grant` 角色与用户组权限模型」。
- **可见性统一入口**：所有列表/详情接口统一走 `expert_visible_to(user)` 一类可见性助手（本人 + 共享 + 用户组授权 + 管理员全量），避免各处手写判定。
  - 依据：Octop `api/common/agent.py` `_user_may_access()` / `expert_visible_to()`。
- **管理员 `as_user` 代理**：管理员可临时以指定用户身份操作（用于排障与代客配置），代理动作全量写审计；普通用户无该能力。
  - 依据：Octop `api/common/agent.py:57`。
- **cron 列表仅 owner 可见**：定时任务列表接口**只返回本人创建的任务**，**管理员也返回空**（不做越权查看）；管理员的运维入口为审计与运行状态，不提供他人任务内容。
  - 依据：Octop `docs/api.md:287`（实证 §2 权限模型）。
- **隔离实现约束**：所有用户维度资源的 repo 必须用 `ScopedRepo` 包装器（D10），保证隔离条件由构造期绑定而非各方法手写。

### FR-18 凭据与密钥治理（v2.0 新增）
- **加密入库**：连接器/IM 通道/模型服务商的 API Key 等凭据一律 Fernet 加密后入库（BLOB），明文永不落盘、永不进日志、永不出现在配置回显中。
  - 依据：Octop `infra/crypto/fernet.py`、`infra/crypto/sealed_repos.py`（`SealedProviderRepo` 等装饰器）。
- **按用途分钥**：至少 `connector` / `bridge` / `sso` / `storage` / `provider` / `voice` / `settings` / `mfa_fernet`；密钥本体存 `secrets` 表（`k` PK / `v` BLOB / `created_at` / `rotated_at`）。
- **OAuth 流程安全**：`state` **一次性消费**（用后即焚，重复使用直接拒绝）；启用 **PKCE**；access token 到期自动刷新，刷新失败标记连接器状态为需重新授权并提示中文文案。
- **密钥轮换命令**：提供 `waimaoban admin rotate-secret <用途>`（如 `rotate-jwt`），轮换后旧密钥立即失效、相关凭据需重新授权或用新钥重新加密；轮换动作写审计。
  - 依据：Octop `cli/commands/admin.py:121 SecretRepo.rotate("jwt", ...)`（轮换即全部 token 失效）。
- **严禁解密失败回退明文（v2.0 明确禁止项）**：Fernet 解密失败必须抛错并提示重新授权；**禁止**返回存储原值、**禁止**把 legacy 明文当作永久兼容路径静默放行、**禁止**在日志中打印原始密文。
  - 依据：Octop `infra/crypto/fernet.py:73-80 open_text()` catch `InvalidToken` 静默返回存储值（坑 15）。
- **凭据状态可审计**：连接器表带 `status` 与 `credential_expires_at`，可查询"哪些凭据即将过期/已失效"。

### FR-19 工作台（行业包）选择（v2.1 新增）

**产品定位**：外贸伴同时服务两条垂直赛道——**外贸（B2B 单证/跟单）**与**跨境电商（选品/内容/独立站）**。用户在**登录页直接选择**进入哪个工作台，系统据此加载对应的行业能力包。

- **可选工作台（首批两个）**：
  - `trade` 外贸工作台——单证审核、跟单、商务邮件、报价助手、汇率监控、贸易知识库
  - `kuajing` 跨境电商工作台——选品验证、广告参谋、Listing 优化、Review 洞察、利润管家、爆款雷达
- **登录页选择流程**：
  1. 登录页展示两张工作台卡片（图标 + 名称 + 能力清单 + 一句话说明），必须**先选工作台再提交凭证**；
  2. 选择结果随登录请求提交（`POST /api/auth/login` 带 `profile` 字段）；
  3. 登录成功后进入该工作台，界面按工作台切换可见模块（导航项、默认专家、预置知识库、默认技能包）。
- **选择即偏好**：登录时选择的��作台写入用户偏好（`users.preferences_json.profile`），**下次登录默认回填**，用户可在登录页改选。
- **管理员可指定**：管理员在用户管理页可为用户设置默认工作台；用户登录时仍可临时改选（改选只影响本次会话偏好，除非勾选"记住我的选择"）。
- **数据不隔离，只做呈现分组**：工作台是**视图与默认资源**的维度，**不是数据权限边界**。用户的专家、技能、知识库、会话在同一账号下互相可见；切换工作台不会删除或迁移任何数据。
  - 理由：工作台是"我这次用哪套能力"的快捷入口，若做成硬隔离会导致"通用专家"无处安放、跨场景资产被迫复制。
- **工作台影响面（具体清单）**：
  1. 登录后默认落地的导航与首页模块；
  2. 「新建专家」时预选的人设模板（外贸→单证审核员/跟单员/商务邮件秘书；跨境电商→广告参谋/选品验证/Listing 优化师）；
  3. 首次进入时**按需提示**安装该工作台的内置技能包（不自动安装，避免越权操作）；
  4. 默认推荐的知识库模板（预置资料清单）；
  5. 新建技能时的技能分类筛选默认值。
- **可切换**：控制台右上角提供工作台切换器（用户级），切换立即生效，不影响已打开的会话。
- **两个工作台共用同一套底座**：单进程、同一控制面库、同一模型配置、同一通道与定时任务；工作台不产生独立实例。
- **不承诺**：不提供工作台级别的独立数据库、独立部署、独立计费；不因选择工作台而改变数据主权边界（FR-19 不削弱 NFR-04）。

## 5. 非功能需求

| # | 要求 |
|---|---|
| NFR-01 性能 | 单条对话首 token ≤ 3s（云 API）；Web 页面加载 ≤ 2s；支持 ≥3 用户同时会话 |
| NFR-02 可靠性 | 进程重启后从数据库完整恢复状态；SQLite WAL 模式；聊天历史零丢失；**v2**：对话 checkpoint 与长期记忆分库存放、审批单落库、定时任务与通道经租约防重（FR-16） |
| NFR-03 安全 | **v2**：密码 Argon2id；JWT 密钥存 `secrets` 表；Fernet 按用途分钥；登录锁定 5 次/900 秒；token 版本号使改密码即全量失效；护栏默认 `block`（fail-closed）；解密失败硬失败不回退明文 |
| NFR-04 数据主权 | 除调用模型 API 外，任何数据不出本机；脱敏开关默认开启手机号/身份证；**v2**：embedding 默认本地 ONNX，知识库默认工具触发式检索（不自动把公司资料塞进上下文） |
| NFR-05 界面语言 | 所有用户可见文案为简体中文，禁止英文 UI（变量名/协议名除外） |
| NFR-06 可维护 | 单人可维护：模块边界清晰、mypy 通过、pytest 覆盖核心路径、ruff 无警告 |
| NFR-07 兼容 | Python 3.12+；Windows 10/11 与主流 Linux；Chrome/Edge 最新两个大版本；数据层同时支持 SQLite（默认）与 PostgreSQL（迁移脚本成对维护） |
| **NFR-08 隔离声明**（v2.0 新增） | 仅 Linux + bwrap 具备 OS 级隔离；Windows/macOS 仅工具路径受限。UI 与文档**禁止**使用"沙箱"字样，必须显示当前平台真实隔离级别 |
| **NFR-09 多实例一致性**（v2.0 新增） | 同一实例被多进程拉起时，cron 与 IM 通道不重复执行/重复消费；审批单与消息不因进程重启丢失 |
| **NFR-10 工作台切换体验**（v2.1 新增） | 登录页工作台选择可用键盘操作并带无障碍标签；切换工作台后首页渲染 ≤ 1s；工作台缺失（未安装对应行业包）时给出中文引导而非报错 |

## 6. 验收标准（节选，完整逐条见实施计划）

- AC-01 全新机器按 README 15 分钟内完成 init→run→Web 对话成功。
- AC-02 两个用户同时登录，互相看不到对方会话与专家（隔离性测试）。
- AC-03 微信发"今天天气如何"→ 收到专家回复，全链路 ≤ 10s。
- AC-04 知识库问答命中时回复末尾带来源引用，未命中时明确说"知识库中没有相关内容"。
- AC-05 未批准前 shell 工具不执行（fail-closed：审批超时=拒绝+留痕）。
- AC-06 kill 进程重启后，进行中的定时任务与通道连接自动恢复。
- AC-14（v2.1）登录页可选择"外贸"或"跨境电商"工作台；选择后进入的界面导航、默认专家模板、技能包推荐与所选一致。
- AC-15（v2.1）切换工作台后，切换前创建的专家、技能、会话**仍然可见可用**，无数据丢失。
- AC-16（v2.1）下次登录时默认回填上次选择的工作台；管理员在用户管理页改选后生效。
- AC-17（v2.2）开发信：生成含占位符的开发信时未填变量被拦截；邮件序列按配置天数生成且同一联系人跨序列去重；高风险措辞检查命中时给出中文提示。
- AC-18（v2.2）询盘：一封测试询盘被正确分类为 `price_compare` / `sample_seeker` / `real_purchase` 之一且给出理由；背调数据源不可用时报告明确标注"该维度数据缺失"而非编造；超过 24 小时未响应的询盘触发提醒。
- AC-19（v2.2）跟单：尾款未标记到账时，放单动作被拦截并写审计；标记到账后放单可正常执行。
- AC-20（v2.2）客诉：登记客诉 → 生成方案草稿 → 关闭后全过程在归档台账可检索到。
- **AC-07（v2.0 新增）** 护栏策略未配置时，危险 shell 命令被**直接拦截**（默认 `block`，不是仅告警）；策略面板可切换为 `warn`/`require_approval` 并即时生效。
- **AC-08（v2.0 新增）** 聊天主链路走 WebSocket（可用抓包/日志验证），SSE 仅在审批恢复与轨迹流出现；断开重连后历史消息与轨迹事件可续传（`after_seq`）。
- **AC-09（v2.0 新增）** 同机拉起两个实例后，同一 cron 任务在同一天内**只执行一次**；IM 通道消息**只被一个实例消费**。
- **AC-10（v2.0 新增）** 产生一条待审批动作后**重启进程**，审批单仍在库中且可继续批准/拒绝（不再出现"重启即丢"）。
- **AC-11（v2.0 新增）** 共享专家/知识库对授权用户组可见且只读；普通用户看不到未授权资源；cron 列表对管理员也**不返回他人任务**。
- **AC-12（v2.0 新增）** 故意破坏密文后读取凭据，系统**报错要求重新授权**，不回退返回密文原文，也不打印密文。
- **AC-13（v2.0 新增）** 在 Windows 与 macOS 上，界面与文档均不出现"沙箱"字样，并显示"当前仅工具路径受限"提示。

## 7. 明确不做（边界）

- 不做移动端 App；不做浏览器自动化/远程桌面（Octop 有，本产品一期不做，接口预留）；不做插件市场与跨实例协同；不做语音。
- 不做非官方微信协议的高并发/营销场景，仅自用小流量。
- **不做 OS 级沙箱（v2.0 明确）**：仅 Linux + bwrap 有 OS 级 jail；**Windows / macOS 不承诺任何进程级隔离**，只提供工具路径受限与工作区隔离，界面不得宣称"沙箱"。
- **不做多租户云托管（v2.0 明确）**：外贸伴是本地私有化部署，不提供 SaaS 托管、多租户计费与云端多租户隔离；FR-16 的"租约"是**同实例多进程防重**机制，不是多租户 SaaS 的租户隔离（此为重要区分，避免误读）。
- **不做浏览器自动化/远程桌面**（v2.0 明确列入不做清单，避免与 Octop 能力混淆）。
- 不做 ERP 集成（报关、退税、订舱，见 FR-15）。

## 8. 待用户提供的后续确认项（开发中会卡住，请提前准备）

1. 云模型 API Key（DeepSeek 或任一 OpenAI 兼容服务商）——填入 `.env`，不要写进仓库。
2. Telegram Bot Token（找 @BotFather 创建）。
3. 微信接入方案确认：一期建议用 `wechaty` + padlocal/puppet-xp 等开源方案之一，需要你在开发时选型并承担协议风险；若不接受风险，可先只做 Telegram。
4. **本地 ONNX embedding 的具体模型选型与量化方式**（待确认；实证仅能确认"onnx 为默认后端"，未给出模型名与维度）。
5. **是否启用 PostgreSQL 部署形态**（待确认；启用则每专家独立记忆 schema 的运维要求更高）。
6. **审批等待超时时长**（待确认：Octop 现值 1800 秒 vs 既有 CONTRACT.md 的 5 分钟，需在 CONTRACT v2 中二选一）。
7. **每日云 API 调用与费用上限**的具体数值（待确认；需要在用量表 `usage_log` 之上加限额策略）。

## 9. v2.0 变更来源

### 9.1 v2.1 追加（工作台选择）

| 改动项 | 依据 | 影响的需求编号 |
|---|---|---|
| 登录页直接选择工作台（外贸 / 跨境电商），选择结果写入用户偏好 | 产品决策（双赛道共用底座）；行业包按磁盘目录可插拔，参照 Octop 专家库启动扫描〔实证 §1 `manager.py:3643`〕 | FR-19、NFR-10 |
| 工作台作为呈现与默认资源维度，**不做数据权限隔离** | 权限三层模型（ScopedRepo + API 助手 + 中间件）〔实证 §2 `api/common/agent.py`〕——工作台不参与 owner 条件 | FR-19、FR-17、AC-08 |
| 行业包未安装时登录不阻断，改为中文引导 | Octop 插件通道的降级思路（连接失败不拖垮主流程）〔实证 §5 `plugin-channels.md`〕 | FR-19、AC-14 |
| 新增 3 个错误码 PROFILE_REQUIRED / PROFILE_INVALID / PROFILE_NOT_INSTALLED | 统一错误 envelope 与 ErrorCode 约定〔技术方案 §18〕 | FR-19 |
| `agents` / `skill_packages` / `knowledge_bases` 增加可空 `profile` 字段（空 = 通用） | 三层存储与资源分类设计〔技术方案 §3、§6.3〕 | FR-19 |

> 依据列中 "实证 §N" 指 `docs/参考-Octop源码实证.md` 的第 N 节；"Octop 路径:行号" 指该笔记中记录的 Octop 源码位置。

| 改动项 | 依据 | 影响的需求编号 |
|---|---|---|
| 护栏默认模式由"拒绝"改为明确 `block`（fail-closed） | 实证 §10（`policy_store.py:18` 默认 `mode="warn"`，仅告警不拦截）；实证 §16 坑 2 | FR-13、FR-08、FR-15 |
| 补 5 个策略分片 hitl/filesystem/pii/skill_scan/tool_guard | 实证 §10（`api/routers/security.py:20-33`） | FR-13 |
| OS 级隔离仅 Linux+bwrap，UI 不得称沙箱 | 实证 §10（`host_dirs.py:102 host_jail_enforced()`、`bwrap.py:159`）、§16 坑 5 | FR-13、NFR-08、AC-13、§7 |
| PII 脱敏必须自研入库、不外置依赖 | 实证 §0（脱敏实现在外部包）、§10、§16 坑 4、坑 17 | FR-13、FR-02 |
| 记忆改为三层存储，长期记忆不存控制面表，PG 下每专家独立 schema | 实证 §2（ADR-002 三层存储；`memories` 表在 Octop 中不存在） | FR-05 |
| 技能改为文件系统 + frontmatter 采用 `name/description/metadata.octop.*`，并加安装安全校验 | 实证 §2、§7（`frontmatter.py:78`、`skill_packages.py:103/38/51/141`） | FR-08 |
| 知识库默认工具触发式检索（`search_knowledge`），可选自动注入 | 实证 §1（知识库非自动注入）、§8（`knowledge/tools.py:98`） | FR-09、FR-04 |
| 分块默认 800 字符/overlap 120，外贸合同类长文档按段落切 | 实证 §8（`chunk.py:6 chunk_text(size=800, overlap=120)`） | FR-09 |
| embedding 改本地 ONNX 默认、远程 API 可选（批量 ≤20） | 实证 §8（`embed.py:17`） | FR-09、NFR-04 |
| 知识库摄取与检索细则（ready 状态过滤、k=8、上下文预算 6000） | 实证 §8（`retrieve.py:25-26,110-114`） | FR-09 |
| Token 预算与自动压缩（上限 128000，trigger 0.85 / keep 0.10 / trim 8000） | 实证 §1（`runtime_limits.py:200`、`settings/compaction.py:24-27`） | FR-02 |
| 工具调用连击上限 40、工具重试 5 次 | 实证 §1（`runtime_limits.py:49,158,170,183-191`、`consecutive_tool_call.py:39`） | FR-02 |
| 聊天主通道改为 WebSocket，SSE 仅用于审批恢复与轨迹流 | 实证 §4（`chat/ws.py:54`；SSE 仅两处）、§17 改进点 4 | FR-04、FR-07 |
| 新增轨迹事件表 `trajectory_events` 用于审计与续传 | 实证 §2（关键表）、§4（`after_seq` / `Last-Event-ID`） | FR-04、FR-13 |
| 密码改 Argon2id，补密码策略（≥8 位含字母数字、14 条 denylist、不得等于旧密码） | 实证 §3（`infra/users/password.py:10,48`） | FR-06 |
| JWT 密钥改存数据库 `secrets` 表；Fernet 按用途分多把密钥 | 实证 §3（`api/deps.py:116`、`infra/server.py:856`）、§10（`crypto/fernet.py`）、§16 坑 1 | FR-06、FR-18、FR-01 |
| 补登录锁定（5 次 / 900 秒 / HTTP 429）与 token 版本号失效 | 实证 §3（`infra/errors.py:200`、`api/deps.py:141-156`）、§16 坑 20 | FR-06 |
| 补 JWT `purpose` 必填 fail-closed、权限键白名单 | 实证 §3（`tokens.py:11-17,44`、`permissions.py:56`、`api/deps.py:226`） | FR-06、FR-13 |
| 新增多租户租约与防重（90s/30s/25s，条件 UPDATE 抢占，丢租约取消执行） | 实证 §5（`infra/db/lease.py`）、§9（`cron.py:219 claim_run` 等）、§17 改进点 9 | FR-16、FR-12、FR-11 |
| 新增资源共享与用户组（shared、user_group、resource_group_grant、as_user、cron 仅 owner 可见） | 实证 §2（`user_group`/`user_group_member`/`resource_group_grant`；`docs/api.md:287`）、§3（`api/common/agent.py:57`） | FR-17、FR-03、FR-09 |
| 新增凭据与密钥治理（Fernet 入库、OAuth state 一次性、PKCE、token 刷新、轮换命令、禁止解密失败回退明文） | 实证 §10（`fernet.py:73-80`）、§3（`cli/commands/admin.py:121`）、§16 坑 15 | FR-18、FR-10、FR-06 |
| 隔离改为 ScopedRepo 包装器 | 实证 §2（权限模型三层，repo 手写 WHERE）、§17 改进点 16 | FR-17、FR-06、FR-03 |
| 错误响应统一信封 `{"error":{"code","message","details"}}` | 实证 §4（`infra/errors.py:397`）、§16 坑 19 | FR-07、FR-13、FR-06 |
| 明确 cron 场景不支持 HITL | 实证 §9（`cron/delivery.py:173-176`）、§17 改进点 10 | FR-12、FR-13 |
| cron trigger 语法与 misfire 宽限（60s / 24h）、时区 Asia/Shanghai、25s 对账 | 实证 §9（`cron/trigger.py:77,34,17-19`、`cron/manager.py:80,162`） | FR-12、FR-16 |
| 通道抽象与消息归一化、session_key 规则、Telegram 审批按钮与二次校验、单 chat 1 req/s | 实证 §5（`message_keys.py:158,112`、`telegram_bridge.py:170,221,290,340,243-244`） | FR-11 |
| 审批单落库 + UUID（Octop 为内存存储 + 16bit pending_id，重启即丢） | 实证 §6（`hitl/store.py:68,13,111`）、§16 坑 18、§17 改进点 1 | FR-13、FR-04（决策 D9） |
| 备份改 tar.gz + manifest 首个 member，恢复不覆盖未备份内容，恢复时轮换 JWT 密钥 | 实证 §13（`system_archive.py:52`、`store.py:135`）、§16 坑 9、坑 10 | FR-14、FR-06 |
| 路径穿越防护与 grep 风险在工具内规避（不做运行时 monkey-patch） | 实证 §10（`host_dirs.py:191,24`、`backend/grep_safety.py`）、§16 坑 16 | FR-13 |
| 微信改为独立适配器插件形态，主仓库零改动 | 实证 §5（插件通道注册流程）、§17 改进点 15 | FR-11 |
| 核心工具集合不可禁用 | 实证 §10（`tool_catalog.py CRITICAL_TOOLS`） | FR-13 |
| 安全逻辑（护栏/PII/审批/记忆召回）自研入库，不外置 pip 依赖 | 实证 §0、§16 坑 17 | FR-13、FR-05、FR-02 |
