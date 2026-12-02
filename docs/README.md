# 外贸伴（WaiMaoBan）—— 本地私有化外贸 AI 工作台

> 一个跑在自己电脑上的"外贸版 WorkBuddy"：多用户、多专家、技能、知识库、微信/Telegram 通道、定时任务，内置单证审核/商务邮件/报价助手等外贸专家，单进程，**客户资料与单证数据不出门**。
> 本仓库当前为**文档与 Cursor 提示词集**阶段，代码由 Michael 使用 Cursor 按提示词逐步生成。

## 商业文档（docs/business/）

| 文档 | 内容 |
|---|---|
| business/市场调研报告.md | 市场规模、需求洞察、目标客户分层、时机与威胁（数据来源已标注） |
| business/竞品分析.md | 小满 OKKI/孚盟/网易外贸通/Agent 创业公司/通用助手三层竞品矩阵与差异化定位 |
| business/商业计划书.md | 执行摘要、商业模式、GTM、财务估算（保守/乐观两档）、风险 |
| business/路演报告.md | 12 页 Pitch Deck 脚本（含讲稿） |
| business/定价计划书.md | 社区版免费 + 专业版 980/年 + 团队版 3,980/年起 + 服务定价体系 |

## 跨境电商产品线商业文档（docs/business-kuajing/，产品名"跨境伴"）

| 文档 | 内容 |
|---|---|
| business-kuajing/市场调研报告.md | 跨境电商 SaaS 220 亿市场、卖家分层、时机与威胁 |
| business-kuajing/竞品分析.md | 领星/店小秘/积加/船长 BI 竞品矩阵，"AI 第二工具"生态位定位 |
| business-kuajing/商业计划书.md | 决策型 AI 专家团、CSV 兜底路径、财务估算 |
| business-kuajing/路演报告.md | 10 页 Pitch 脚本 |
| business-kuajing/定价计划书.md | 专业版 780/年 + 工作室版 2,980/年起 + 爆款雷达 Pro 980/年 |
| business-kuajing/行业包能力规格-爆款全链路.md | FR-K01~K06：爆款雷达/合规跟款（IP 红线 fail-closed）/爆款预测提前布局/视频内容管线/TikTok 运营/独立站建设运维 |

## 架构总览

```mermaid
graph TB
    subgraph 入口
        W[Web 控制台]
        TG[Telegram]
        WX[微信]
        CR[定时任务]
    end
    subgraph 外贸伴主进程
        PR[Processor 统一消息管线]
        AG[AgentRuntime 专家运行时]
        LL[LLMRunner<br/>云API/Ollama]
        SK[技能] KB[知识库RAG] ME[记忆] TL[工具总线+审批]
        API[FastAPI]
        DB[(SQLite 控制面)]
    end
    W & TG & WX & CR --> PR --> AG
    AG --> LL & SK & KB & ME & TL
    PR & AG & API --> DB
```

## 数据流

```mermaid
flowchart LR
    A[消息进入<br/>Web/IM/cron] --> B[归一化 InboundMessage]
    B --> C[路由到绑定专家]
    C --> D[组装上下文<br/>人设+窗口+记忆+KB命中]
    D --> E[LLM 流式生成]
    E --> F{需要工具?}
    F -- 普通 --> G[直接执行]
    F -- 敏感 --> H[审批单 等用户批准<br/>超时=拒绝留痕]
    G & H --> E
    E --> I[落库+抽取记忆]
    I --> J[原路返回回复]
```

## 文档索引（按阅读顺序）

| 文档 | 内容 | 什么时候读 |
|---|---|---|
| docs/PRD.md | 背景、用户故事、FR-01~FR-19、NFR、验收标准、已锁定决策 | 开始任何开发前 |
| docs/技术方案.md | 架构、三层存储、数据模型、§22 工作台机制、风险、与 Octop 差异 | M0 之前通读 |
| docs/实施计划.md | M0–M13 里程碑 ↔ 提示词 P0–P13 映射 + 阶段红线 | 排期时 |
| docs/CONTRACT.md | 模块依赖、线程模型、状态机、错误传播、fail-closed 清单、外部依赖边界 | 每个提示词都隐式引用 |
| docs/API.md | REST 端点、WebSocket/SSE 协议、错误码表（272 条） | P4/P5 开发时 |
| docs/参考-Octop源码实证.md | Octop v1.0.3b7 源码研究结论（17 节）：可借鉴设计与 20 条已知坑 | 设计与排错时查证 |
| docs/business/外贸全流程能力蓝图.md | 外贸 8 大阶段 ↔ 外贸伴能力覆盖度对照表（含明确不做的边界） | 讨论外贸功能范围时 |
| docs/business-kuajing/跨境电商全流程能力蓝图.md | 跨境电商 10 环节 ↔ 跨境伴能力覆盖度对照表 | 讨论跨境功能范围时 |
| docs/Cursor操作手册.md | Cursor Agent 操作方法、快捷键、进阶功能、本项目纪律 | 开工前 |
| prompts/README.md | Cursor 提示词索引与执行顺序 | 每次开工 |

## 工作台（外贸 / 跨境电商）

登录页先选工作台再填凭证，选择结果记入用户偏好（下次登录回填）：

| 工作台 | 行业能力包 | 预置专家模板 |
|---|---|---|
| 外贸工作台 `trade` | 开发信体系、询盘处理与背调、单证审核、报价、跟单履约、客诉闭环、汇率监控、贸易知识库 | 单证审核员、询盘处理员、跟单员、商务邮件秘书 |
| 跨境电商工作台 `kuajing` | 开店合规、选品测款、商品与 Listing 运营、内容与流量、广告诊断、客服与评价、库存补货、财务复盘 | 广告参谋、选品验证师、Listing 优化师 |

**工作台是呈现与默认资源的维度，不是数据权限边界**——切换后原有专家、技能、知识库、会话全部照常可见〔PRD FR-19 / 技术方案 §22〕。

## 快速开始（Cursor 用户）

1. 新建空项目目录，把本目录 `docs/`、`prompts/` 复制进去。
2. 把 `cursor-rules/` 下三个 `.mdc` 复制到项目 `.cursor/rules/`（公共约束自动生效，提示词正文不再重复）。
3. 打开 Cursor，按 `prompts/README.md` 的顺序逐条执行：把 `prompts/P0.md` 全文粘贴给 Agent 即可。
4. **禁止跳步**：每条提示词开头有强制前置检查，缺前置文件就停下补前置，不允许 AI 自行编造前置产物。

## 当前状态

- [x] 文档集 v2.1（PRD / 技术方案 / 实施计划 / API / CONTRACT / 源码实证 / 操作手册）
- [x] Cursor 提示词集 P0–P13 + 规则文件
- [x] 商业文档两套（外贸 / 跨境电商）与爆款全链路能力规格
- [ ] M0 骨架（待开发）
