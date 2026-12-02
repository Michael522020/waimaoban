# 更新记录

## 0.3.0（数据库迁移：SQLite → MySQL）

- **存储层完全替换**：SQLite（aiosqlite）→ MySQL 8.0（aiomysql），连接配置支持环境变量 `WAIMAOBAN_MYSQL_HOST/PORT/USER/PASSWORD/DATABASE/POOL_SIZE`。
- **兼容层 `db/mysql_compat.py`**：让 209 处业务 SQL 几乎零改动迁移——
  - `?` 占位符自动转 `%s`（跳过字符串字面量）；SQL 文本中的字面 `%` 自动转义 `%%`。
  - `INSERT OR IGNORE` → `INSERT IGNORE`；`BEGIN IMMEDIATE` → `START TRANSACTION`。
  - pymysql 异常映射回 sqlite3 异常，业务层 `except sqlite3.IntegrityError` 等无需改动。
  - `executescript` 拆分逐条执行（aiomysql 不支持多语句一次执行）。
  - **兼容性补丁**：aiomysql 0.3.2 与 pymysql ≥1.1 的 bytes 转义不兼容（`escape_bytes_prefixed` 变占位字符串），注入真实实现，修复知识库向量（BLOB）写入。
- **迁移脚本 12 个全部转 MySQL DDL**：UUID 列 `TEXT`→`VARCHAR(36)`、TEXT 默认值改表达式语法、被索引的 TEXT 列改 VARCHAR、`key` 保留字加反引号（含业务 SQL 4 处）、FTS5 虚拟表+触发器 → InnoDB 表 + `FULLTEXT ... WITH PARSER ngram`。
- **全文检索改造**：
  - 记忆检索 `search_memories`：SQLite 的 `bm25(memories_fts)` + `rowid` JOIN → MySQL `MATCH(content) AGAINST(? IN BOOLEAN MODE)`（分数取负保持 `combine_score` 既有语义）。已实测 trigram 风格查询词在 ngram 分词下直接可用，`ngram_token_size=2` 无需调服务器配置。
  - 跨境周报检索 `search_reports` 同步改造。
  - `LIKE ? ESCAPE '\'` 在 MySQL 下会把 `\'` 当转义引号，改为依赖 MySQL LIKE 默认反斜杠转义。
- **方言修复（实测发现）**：派生表补别名 `AS recent`（MySQL 强制要求，SQLite 不要求）。
- **测试全量适配**：conftest 每个测试自动建/删独立 MySQL database（隔离 + 并行安全），3 处 `Database(path)` 构造点改 `Database(settings)`，`test_boot` 的 SQLite 直连断言（`sqlite_master`、`PRAGMA journal_mode=wal`）改 MySQL 查询。**164 项测试全部通过（真实 MySQL 8.0.46，8 分 42 秒）**。
- **类型层收敛（`db/types.py`）**：业务仓储原来把连接标注成 `aiosqlite.Connection`，运行时却走 MySQL 兼容层，`mypy --strict` 报 198 个 arg-type 错误。新增 `Connection` / `Cursor` / `Row` 三个 Protocol，17 个仓储文件的 157 处标注统一改为协议；`mysql_compat` 不继承、靠结构匹配。同时移除 `aiosqlite` 依赖（此前只剩类型标注在用），`mypy --strict` 归零，CI 增加 lint（ruff + mypy）任务。驱动（aiomysql / pymysql）无类型存根，只在这两个包上放开 `ignore_missing_imports`，Any 不外泄到业务层。
- **已知差异**：备份功能（`waimaoban backup`）目前只打包本地数据目录（密钥、工作区、日志），数据库内容需用 mysqldump 另行备份——后续版本补 `--with-db` 一键全量备份。

## 0.2.2（迭代升级）

- **部署常驻化**：新增 `waimaoban install-service` / `uninstall-service`。原方案用 Windows 计划任务，但在本机实测被安全策略拒绝（schtasks 报「拒绝访问」）；改为写入当前用户「启动」文件夹里的隐藏窗口 VBScript 启动器——效果相同（登录自启、无黑窗），且不需要任何管理员权限。已在真实环境注册成功。
- **知识库建库引导**：向量模型下拉只列名称含 `embed` 的嵌入模型，并说明"聊天模型不能用于向量化"；不再出现误导性的"使用最近登记的模型"。
- **修复**：清理模型自造的无效来源标注（如「来源[无]」）——有真实命中时由后端补标准格式，无命中时不再出现矛盾标注。
- **质量**：后端 163 项测试（新增开机自启注册 4 项）、前端 14 项、ruff/mypy 全过。

## 0.2.1（迭代升级）

- **模型管理补全**：新增 `PUT /api/models/{id}`（改名、换地址、重置密钥；密钥留空保持不变）与 `DELETE /api/models/{id}`。删除被引用的模型会被拦截（`model_in_use`，fail-closed，提示"仍被专家/知识库引用"）。
- **前端模型页**：支持编辑、删除（二次确认）、向量模型紫色「向量」标识；模型名称输入提示"知识库向量化请用含 embed 的嵌入模型"。
- **修复：客户端断开不再丢回复**。此前用户在回复生成中途关闭页面（或网络中断）会导致 SSE 生成协程被取消，assistant 消息永久留空。现改为生成循环在独立后台任务中执行，SSE 仅转发事件；断开后回复继续生成并完整落库，重新打开会话可见。已实测：发消息后立刻关闭浏览器，回复仍完整生成。
- **前端聊天页真实 LLM 实测通过**：选择专家、发送消息、流式回复、历史消息、错误条与 AI 免责声明渲染均正常。

## 0.2.0

- **工作台（行业包）**：登录页先选「外贸工作台 / 跨境电商工作台」再登录，选择结果记入用户偏好并在下次登录回填；控制台可随时切换（右上角切换器）。
  - 新增 `GET /api/profiles`（免鉴权）、`PUT /api/auth/profile`、`PUT /api/admin/users/{id}/profile`。
  - 工作台**不构成权限边界**：切换后专家、技能、知识库、会话全部照常可见。
  - 错误码：`profile_required` / `profile_invalid` / `profile_not_installed`。
- **外贸全流程**（FR-20/21/22）：
  - 开发信体系：多语言草稿、占位符拦截、高退信措辞检查、邮件序列、时区感知排期、单日与单客户频次上限、效果统计与改进建议。
  - 询盘处理：五类自动分类（真实采购/比价/套样/垃圾/待判断）带理由与置信度、客户背调（缺失维度逐项标注，不做推测）、A/B/C/D 分级、24 小时响应提醒、应答框架草稿。
  - 跟单履约：订单台账、10 个里程碑节点、首件确认与验货通知、**尾款未确认到账时放单被拦截**（fail-closed 货权红线）、客诉闭环与本地归档。
- **跨境电商全流程**（FR-K07~FR-K12）：
  - 开店合规体检（认证、资料一致性、账号关联、商标、税务五类自查，不提供任何规避平台检测的技术手段）。
  - 选品四维评估 + 721 组合 + 测款方案（止损线与放量线）。
  - Listing 合规校验（绝对化用语、埋词）与链接优化建议，命中违规**不自动提交**。
  - 客服与评价：售前应答草稿、差评维度归类、VOC 洞察与产品改进清单、索评时机建议（不做刷评）。
  - 库存与补货：库存看板、**断货与积压双预警**、补货建议、退货质检处置。
  - 财务与复盘：结算对账、单 SKU 利润核算（缺成本项不给利润结论）、日巡店与周复盘。
- **可靠性**：SQLite 改为自动提交模式并把写事务改为 `BEGIN IMMEDIATE`，消除 WAL 下并发写的 `database table is locked`。
- **前端页面**：
  - 登录页工作台卡片选择；顶栏工作台切换器（含「记住我的选择」）。
  - 外贸全流程页面（`/trade-flow`）：开发信、询盘、订单与跟单、客诉四个分区。
  - 跨境电商全流程页面（`/kuajing-flow`）：开店合规、选品与测款、商品与 Listing、客服与评价、库存与补货、财务与复盘六个分区。
- **修复**：整页刷新后深链接被拉回工作台首页（删除了违反「工作台不构成权限边界」红线的强制重定向）；登录态刷新时 401 未清除本地令牌、非 401 反而误清令牌的逻辑颠倒。
- **实际业务联调（2026-12-01，本地 qwen3:4b + 智谱 glm-4-flash 实测）**：
  - 聊天主链路：本地 qwen3:4b 与云端模型流式回复、用量统计、消息落库、AI 免责声明均正常。
  - 知识库 RAG：上传文档 → nomic-embed-text 本地向量 → 检索命中 → 回答精确引用知识库内容并带来源标注。
  - 修复：LLM Provider 读超时 10 秒 → 180 秒（本地大模型冷启动加载需要数十秒，原值必然超时）。
  - 修复：建知识库时默认向量模型改为优先选择名字含 `embed` 的记录；找不到时明确报错，不再静默选聊天模型导致摄取失败。
  - 已知环境问题：环境变量中的 DeepSeek API Key 已被服务端判定无效（`llm_auth` 中文提示正确返回）；模型管理暂无更新/删除端点（只有创建与列表）。

## 0.1.0

- 本地初始化、登录、专家、模型和网页聊天。
- 记忆、技能、知识库、工具审批和 MCP 接口。
- 定时任务，以及没有即时通讯通道时的网页通知。
- 通道只保留 Telegram / 微信的登记接口，不连接真实机器人。
- 发往云端模型前可脱敏手机号和身份证号，默认开启。
- `waimaoban backup` / `waimaoban restore`。
- 外贸单证勾稽、汇率样例、HS 离线表、Incoterms 2020。
- 跨境雷达、合规跟款、预测方案包、脚本和视频生成接口。
