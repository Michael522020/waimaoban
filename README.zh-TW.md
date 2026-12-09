# 外貿伴

[English](README.md) · [简体中文](README.zh-CN.md) · **繁體中文** · [日本語](README.ja.md) · [한국어](README.ko.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md) · [Português](README.pt-BR.md) · [العربية](README.ar.md)

[![CI](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml/badge.svg)](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

本地私有化的外貿與跨境助手。業務資料留在你自己的 MySQL 上，只有模型呼叫會連到外部網路。

## 快速開始

1. 安裝 Python 3.12 和 **MySQL 8.0**（需先建立一個空資料庫，例如 `waimaoban`）。
2. 在專案目錄執行 `uv sync`。
3. 設定資料庫連線（環境變數，或寫進 `~/.waimaoban/config.json`）：

   ```bash
   export WAIMAOBAN_MYSQL_HOST=127.0.0.1
   export WAIMAOBAN_MYSQL_PORT=3306
   export WAIMAOBAN_MYSQL_USER=root
   export WAIMAOBAN_MYSQL_PASSWORD=你的密碼
   export WAIMAOBAN_MYSQL_DATABASE=waimaoban
   ```

4. 初始化管理員：`uv run waimaoban init`。
5. 啟動：`uv run waimaoban run`，瀏覽器開啟 `http://127.0.0.1:8088`。
6. 在「模型」頁登記一個 OpenAI 相容服務或本機 Ollama，再建立專家並開始對話。

金鑰放在資料目錄的 `secrets/` 或專案根目錄的 `.env`，不要寫進儲存庫。資料庫密碼同理，不要寫死在程式裡。

## 架構

```mermaid
graph LR
    server[服務組裝] --> api[網頁介面]
    server --> agent[專家執行環境]
    server --> channels[通道介面]
    server --> cron[排程任務]
    agent --> llm[模型]
    agent --> tools[工具與審批]
    agent --> kb[知識庫]
    cron --> agent
    channels --> agent
```

網頁與排程任務都進同一個專家執行環境。Telegram 和微信目前只保留通道介面，不建立真實連線；時間到了的結果會寫在「排程任務」頁的通知裡。

## 常用指令

- `waimaoban init`：建立資料目錄、資料庫與管理員。
- `waimaoban run`：啟動網頁、排程與通道介面。
- `waimaoban backup`：把資料目錄打包成帶時間戳的壓縮檔，不包含虛擬環境。
- `waimaoban restore 備份.zip`：還原資料。備份版本無法辨識時會拒絕還原。

預設資料目錄是 `~/.waimaoban`。可以用環境變數 `WAIMAOBAN_DATA_DIR` 指到其他位置。

## 外貿與跨境

- 專家裡可以選擇外貿與跨境人設。
- 「單據審核」依信用狀、商業發票與提單做勾稽。結果僅供參考，正式單據仍需人工複核。不對接報關系統。
- 「跨境」可以匯入關鍵字資料產生週報。缺少的維度會標明「該維度資料缺失」，不會編造數字。要求複製商標或標識會被拒絕。
- 影片生成沒有金鑰時，頁面與介面會提示把金鑰放到 `secrets/media/video.credential`。

## 常見問題

**登入失敗。** 先確認已經執行過 `waimaoban init`，密碼至少 8 碼且同時包含字母與數字。

**專家沒有回應。** 到「模型」頁檢查位址與金鑰，並確認專家已綁定模型。

**排程任務沒有發到微信。** 目前尚未接入微信與 Telegram。請在「排程任務」頁查看任務通知。

**還原備份後資料表結構落後。** `restore` 會繼續執行尚未套用的遷移。來自更高未知版本的壓縮檔會被拒絕。

## 部署

- Windows：`deploy/windows/install-task.ps1` 註冊開機啟動。需要自行確認工作排程器權限。
- Linux：`deploy/systemd/waimaoban.service`。
- Docker：`deploy/docker/compose.yaml` 是實驗性範例，不要把金鑰打進映像檔。

## 開發與測試

測試直接打真實 MySQL，不 mock 資料庫：`tests/conftest.py` 會為每個測試建立一個獨立空資料庫、跑完所有遷移、結束時刪除，所以並行執行也不會互相干擾。

```bash
# 1. 安裝相依套件（含測試工具）
uv sync --extra dev

# 2. 指向一個可用的 MySQL 8.0（帳號需要有 CREATE/DROP DATABASE 權限）
export WAIMAOBAN_TEST_MYSQL_HOST=127.0.0.1
export WAIMAOBAN_TEST_MYSQL_PORT=3306
export WAIMAOBAN_TEST_MYSQL_USER=root
export WAIMAOBAN_TEST_MYSQL_PASSWORD=你的密碼

# 3. 執行測試與靜態檢查
uv run pytest -q                      # 快速套件（預設跳過慢用例）
uv run pytest -m slow -q              # 只跑慢用例，約 80 秒
uv run pytest -m "" -q                # 全量，約 8 分鐘
uv run ruff check src tests scripts
uv run mypy            # strict，0 issue
```

GitHub Actions 用同樣的方式執行：`.github/workflows/ci.yml` 起一個 `mysql:8.0` service 容器，`lint` 任務跑 ruff + mypy，`test` 任務跑全部 pytest。MySQL 8 預設的 `caching_sha2_password` 認證需要 `cryptography`，已放進 `dev` 相依套件。

### 慢用例

少數用例要等真實時間或起真實行程：排程任務逾時、MCP 服務卡住、子行程啟動網頁服務、bcrypt 雜湊。它們標了 `@pytest.mark.slow`，**預設不跑**（`addopts = "-m 'not slow'"`），確保 PR 套件夠快。`.github/workflows/nightly.yml` 每天跑一次。

凡是要等真實時鐘或起行程的用例，都加上這個標記：

```python
@pytest.mark.slow
def test_call_timeout_is_told_to_the_model(...) -> None:
    ...
```

### 多語言文件

本 README 有十個語言版本，靠各檔案頂部的切換條互相跳轉。有個校驗腳本防止它們走樣：

```bash
uv run python scripts/check_readme_i18n.py
```

它檢查：切換條是否鏈到其餘全部語言、粗體是否恰好標出目前語言 章節結構是否一致、每個程式碼區塊的可執行內容是否逐字相同、mermaid 圖的節點序列是否一致、徽章網址是否統一，以及只有阿拉伯語版本被 `<div dir="rtl">` 包裝。註解可以本地化，指令和變數名不行。同一套檢查也掛在 `pytest` 下（`tests/unit/test_readme_i18n.py`），一旦走樣就會擋住建置。

### 型別約定

業務儲存層的函式簽章統一寫 `db/types.py` 裡的 `Connection` / `Row` 協議，不直接引用任何驅動型別：

```python
from waimaoban.db.types import Connection, Row

async def get_admin_id(connection: Connection) -> str | None:
    cursor = await connection.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1")
    row = await cursor.fetchone()
    return None if row is None else str(row["id"])
```

`db/mysql_compat.py` 的實作不繼承這些協議，靠結構化型別自動符合；換驅動時只要提供 `execute` / `executemany` / `executescript` / `commit` / `rollback` / `close` 這套最小介面，業務層一行都不用改。驅動本身（aiomysql、pymysql）沒有型別存根，所以 `pyproject.toml` 裡對這兩個套件單獨放寬 `ignore_missing_imports`——`Any` 只允許停在驅動邊界，不往業務層漏。

## 授權條款

MIT，見 [LICENSE](LICENSE)。
