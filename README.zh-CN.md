# 外贸伴

[English](README.md) · **简体中文** · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md) · [Português](README.pt-BR.md) · [العربية](README.ar.md)

[![CI](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml/badge.svg)](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

本地私有的外贸与跨境助手。业务数据留在你自己的 MySQL 上，只有模型调用会出网。

## 快速开始

1. 安装 Python 3.12 和 **MySQL 8.0**（需先建一个空库，例如 `waimaoban`）。
2. 在项目目录执行 `uv sync`。
3. 配置数据库连接（环境变量，或写进 `~/.waimaoban/config.json`）：

   ```bash
   export WAIMAOBAN_MYSQL_HOST=127.0.0.1
   export WAIMAOBAN_MYSQL_PORT=3306
   export WAIMAOBAN_MYSQL_USER=root
   export WAIMAOBAN_MYSQL_PASSWORD=你的密码
   export WAIMAOBAN_MYSQL_DATABASE=waimaoban
   ```

4. 初始化管理员：`uv run waimaoban init`。
5. 启动：`uv run waimaoban run`，浏览器打开 `http://127.0.0.1:8088`。
6. 在「模型」页登记一个 OpenAI 兼容服务或本机 Ollama，再创建专家并开始聊天。

密钥放在数据目录的 `secrets/` 或项目根的 `.env`，不要写进仓库。数据库密码同理，不要硬编码。

## 架构

```mermaid
graph LR
    server[服务装配] --> api[网页接口]
    server --> agent[专家运行时]
    server --> channels[通道接口]
    server --> cron[定时任务]
    agent --> llm[模型]
    agent --> tools[工具与审批]
    agent --> kb[知识库]
    cron --> agent
    channels --> agent
```

网页、定时任务都进同一个专家运行时。Telegram 和微信目前只保留通道接口，不建立真实连接；到点结果写在「定时任务」页的通知里。

## 常用命令

- `waimaoban init`：创建数据目录、数据库和管理员。
- `waimaoban run`：启动网页、调度和通道接口。
- `waimaoban backup`：把数据目录打成带时间戳的压缩包，不包含虚拟环境。
- `waimaoban restore 备份.zip`：恢复数据。备份版本无法识别时会拒绝恢复。

默认数据目录是 `~/.waimaoban`。可以用环境变量 `WAIMAOBAN_DATA_DIR` 指到别的位置。

## 外贸与跨境

- 专家里可以选择外贸和跨境人设。
- 「单证审核」按信用证、发票和提单做勾稽。结果只供参考，正式单据要人工复核。不对接报关系统。
- 「跨境」可以导入关键词数据生成周报。缺的维度会标明「该维度数据缺失」，不会编造数字。要求复制商标或标识会被拒绝。
- 视频生成没有密钥时，页面和接口会提示把密钥放到 `secrets/media/video.credential`。

## 常见问题

**登录失败。** 先确认已经执行过 `waimaoban init`，密码至少 8 位且同时包含字母和数字。

**专家不回复。** 到「模型」页检查地址和密钥，并确认专家已绑定模型。

**定时任务没有发到微信。** 当前没有接入微信和 Telegram。请在「定时任务」页查看任务通知。

**备份恢复后表结构落后。** `restore` 会继续执行尚未应用的迁移。来自更高未知版本的压缩包会被拒绝。

## 部署

- Windows：`deploy/windows/install-task.ps1` 注册开机启动。需要自行确认任务计划程序权限。
- Linux：`deploy/systemd/waimaoban.service`。
- Docker：`deploy/docker/compose.yaml` 是实验性示例，不要把密钥打进镜像。

## 开发与测试

测试直接打真实 MySQL，不 mock 数据库：`tests/conftest.py` 会为每个测试建一个独立空库、跑完全部迁移、结束时删掉，所以并发跑也不会互相干扰。

```bash
# 1. 装依赖（含测试工具）
uv sync --extra dev

# 2. 指向一个可用的 MySQL 8.0（账号需要有 CREATE/DROP DATABASE 权限）
export WAIMAOBAN_TEST_MYSQL_HOST=127.0.0.1
export WAIMAOBAN_TEST_MYSQL_PORT=3306
export WAIMAOBAN_TEST_MYSQL_USER=root
export WAIMAOBAN_TEST_MYSQL_PASSWORD=你的密码

# 3. 跑测试与静态检查
uv run pytest -q                      # 快速套件（默认跳过慢用例）
uv run pytest -m slow -q              # 只跑慢用例，约 80 秒
uv run pytest -m "" -q                # 全量，约 8 分钟
uv run ruff check src tests scripts
uv run mypy            # strict，0 issue
```

GitHub Actions 用同样的方式跑：`.github/workflows/ci.yml` 起一个 `mysql:8.0` service 容器，`lint` 任务跑 ruff + mypy，`test` 任务跑全部 pytest。MySQL 8 默认的 `caching_sha2_password` 认证需要 `cryptography`，已放进 `dev` 依赖。

### 慢用例

少数用例要等真实时间或起真实进程：定时任务超时、MCP 服务挂起、子进程启动网页服务、bcrypt 哈希。它们标了 `@pytest.mark.slow`，**默认不跑**（`addopts = "-m 'not slow'"`），保证 PR 套件够快。`.github/workflows/nightly.yml` 每天跑一次。

凡是要等真实时钟或起进程的用例，都加上这个标记：

```python
@pytest.mark.slow
def test_call_timeout_is_told_to_the_model(...) -> None:
    ...
```

### 多语言文档

本 README 有十个语言版本，靠各文件顶部的切换条互相跳转。有个校验脚本防止它们走样：

```bash
uv run python scripts/check_readme_i18n.py
```

它检查：切换条是否链到其余全部语言、粗体是否恰好标出当前语言、章节结构是否一致、每个代码块的可执行内容是否逐字相同、mermaid 图的节点序列是否一致、徽章地址是否统一，以及只有阿拉伯语版本被 `<div dir="rtl">` 包裹。注释可以本地化，命令和变量名不行。同一套检查也挂在 `pytest` 下（`tests/unit/test_readme_i18n.py`），一旦走样就会挡住构建。

### 类型约定

业务仓储的签名统一写 `db/types.py` 里的 `Connection` / `Row` 协议，不直接引用任何驱动类型：

```python
from waimaoban.db.types import Connection, Row

async def get_admin_id(connection: Connection) -> str | None:
    cursor = await connection.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1")
    row = await cursor.fetchone()
    return None if row is None else str(row["id"])
```

`db/mysql_compat.py` 的实现不继承这些协议，靠结构匹配满足；换驱动时只要提供 `execute` / `executemany` / `executescript` / `commit` / `rollback` / `close` 这套最小接口，业务层一行都不用改。驱动本身（aiomysql、pymysql）没有类型存根，所以 `pyproject.toml` 里对这两个包单独放开了 `ignore_missing_imports`——Any 只允许停在驱动边界，不往业务层漏。

## 许可证

MIT，见 [LICENSE](LICENSE)。
