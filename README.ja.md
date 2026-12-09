# 外貿伴（Waimaoban）

[English](README.md) · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md) · **日本語** · [한국어](README.ko.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md) · [Português](README.pt-BR.md) · [العربية](README.ar.md)

[![CI](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml/badge.svg)](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

ローカル完結型の貿易・越境 EC アシスタント。業務データは自分の MySQL に残り、外部に出るのはモデル呼び出しだけです。

## クイックスタート

1. Python 3.12 と **MySQL 8.0** を導入し、空のデータベースを 1 つ作成します（例：`waimaoban`）。
2. プロジェクトディレクトリで `uv sync` を実行します。
3. データベース接続を設定します（環境変数、または `~/.waimaoban/config.json` に記述）：

   ```bash
   export WAIMAOBAN_MYSQL_HOST=127.0.0.1
   export WAIMAOBAN_MYSQL_PORT=3306
   export WAIMAOBAN_MYSQL_USER=root
   export WAIMAOBAN_MYSQL_PASSWORD=your-password
   export WAIMAOBAN_MYSQL_DATABASE=waimaoban
   ```

4. 管理者を作成します：`uv run waimaoban init`。
5. 起動します：`uv run waimaoban run`。ブラウザで `http://127.0.0.1:8088` を開きます。
6. 「モデル」画面で OpenAI 互換サービスかローカルの Ollama を登録し、エキスパートを作成して会話を始めます。

API キーはデータディレクトリの `secrets/`、またはプロジェクト直下の `.env` に置いてください。リポジトリには絶対にコミットしないでください。データベースのパスワードも同様で、コードに直接書かないでください。

## アーキテクチャ

```mermaid
graph LR
    server[サービスの組み立て] --> api[Web API]
    server --> agent[エキスパート実行環境]
    server --> channels[チャネルアダプタ]
    server --> cron[スケジューラ]
    agent --> llm[モデル]
    agent --> tools[ツールと承認]
    agent --> kb[ナレッジベース]
    cron --> agent
    channels --> agent
```

Web 画面もスケジューラも同じエキスパート実行環境に入ります。Telegram と WeChat はアダプタの口だけを用意しており、実接続は行いません。時刻になった処理の結果は「スケジューラ」画面の通知に書き出されます。

## コマンド

- `waimaoban init` — データディレクトリ、データベース、管理者を作成します。
- `waimaoban run` — Web 画面、スケジューラ、チャネルアダプタを起動します。
- `waimaoban backup` — データディレクトリをタイムスタンプ付きのアーカイブにまとめます（仮想環境は含みません）。
- `waimaoban restore backup.zip` — アーカイブから復元します。バージョンを判別できない新しいアーカイブは拒否されます。

データディレクトリの既定値は `~/.waimaoban` です。`WAIMAOBAN_DATA_DIR` で別の場所を指定できます。

## 貿易と越境 EC

- エキスパートには貿易向け・越境 EC 向けのペルソナがあらかじめ用意されています。
- **書類チェック**は信用状、商業送り状、船荷証券を突き合わせて照合します。結果は参考情報であり、正式な書類は人が確認する必要があります。通関システムとの連携はありません。
- **越境 EC** ではキーワードデータを取り込んで週報を作成します。欠けている項目は「この項目のデータなし」と明示し、数字をでっち上げることはしません。商標やロゴの複製を求める依頼は拒否します。
- **動画生成**は既定ではキー未設定です。画面と API の両方が、`secrets/media/video.credential` にキーを置くよう案内します。

## よくある質問

**ログインできない。** `waimaoban init` を実行済みか確認してください。パスワードは 8 文字以上で、英字と数字の両方を含む必要があります。

**エキスパートが返答しない。** 「モデル」画面で接続先とキーを確認し、エキスパートにモデルが紐づいているか確かめてください。

**スケジュールした結果が WeChat に届かない。** WeChat と Telegram はまだ実接続していません。「スケジューラ」画面の通知一覧をご確認ください。

**復元後にテーブル定義が古い。** `restore` は未適用のマイグレーションを続けて実行します。未知の、より新しいバージョンのアーカイブは拒否されます。

## デプロイ

- Windows：`deploy/windows/install-task.ps1` でログオン時の自動起動を登録します。タスクスケジューラの権限はご自身で確認してください。
- Linux：`deploy/systemd/waimaoban.service`。
- Docker：`deploy/docker/compose.yaml` は実験的なサンプルです。イメージにキーを埋め込まないでください。

## 開発とテスト

テストは実際の MySQL に対して実行し、データベースをモックしません。`tests/conftest.py` がテストごとに空のデータベースを作成し、すべてのマイグレーションを流し、終了時に削除します。そのため並行実行しても互いに干渉しません。

```bash
# 1. 依存関係を導入（テストツールを含む）
uv sync --extra dev

# 2. 利用可能な MySQL 8.0 を指定（アカウントに CREATE/DROP DATABASE 権限が必要）
export WAIMAOBAN_TEST_MYSQL_HOST=127.0.0.1
export WAIMAOBAN_TEST_MYSQL_PORT=3306
export WAIMAOBAN_TEST_MYSQL_USER=root
export WAIMAOBAN_TEST_MYSQL_PASSWORD=your-password

# 3. テストと静的チェックを実行
uv run pytest -q                      # 高速スイート（slow は既定で除外）
uv run pytest -m slow -q              # slow のみ、約 80 秒
uv run pytest -m "" -q                # 全部、約 8 分
uv run ruff check src tests scripts
uv run mypy            # strict、指摘ゼロ
```

GitHub Actions も同じ手順です。`.github/workflows/ci.yml` が `mysql:8.0` の service コンテナを起動し、`lint` ジョブが ruff と mypy、`test` ジョブが pytest 全件を実行します。MySQL 8 の既定認証 `caching_sha2_password` には `cryptography` が必要なため、`dev` の依存に含めています。

### 遅いテストケース

一部のテストは実時間の待機や実プロセスの起動を伴います：スケジュールタスクのタイムアウト、MCP サーバーのハング、サブプロセスでの Web サーバー起動、bcrypt ハッシュなど。これらは `@pytest.mark.slow` を付け、**既定では実行しません**（`addopts = "-m 'not slow'"`）。PR スイートを速く保つためです。`.github/workflows/nightly.yml` が毎日 1 回実行します。

実時間の待機やプロセス起動を伴うテストには、このマーカーを付けてください：

```python
@pytest.mark.slow
def test_call_timeout_is_told_to_the_model(...) -> None:
    ...
```

### 多言語ドキュメント

この README は 10 言語版があり、各ファイルの先頭の切り替えバーから相互にジャンプできます。ずれ防止のためチェッカーを用意しています：

```bash
uv run python scripts/check_readme_i18n.py
```

チェックする内容は、切り替えバーが全言語へリンクしているか（并且太字が現在の言語 1 つだけか）、章構成が一致しているか、コードブロックの実行可能な部分が言語間で完全に一致しているか、mermaid 図のノード順序が一致しているか、バッジの URL が揃っているか、そしてアラビア語版のみ `<div dir="rtl">` で包まれているかです。コメントは翻訳して構いませんが、コマンドと変数名は一字一句同じでなければなりません。同じ検査は `pytest` にも組み込まれています（`tests/unit/test_readme_i18n.py`）ので、ずれがあればビルドが止まります。

### 型の契約

リポジトリ層のシグネチャは、ドライバの型ではなく `db/types.py` の `Connection` / `Row` プロトコルで書きます：

```python
from waimaoban.db.types import Connection, Row

async def get_admin_id(connection: Connection) -> str | None:
    cursor = await connection.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1")
    row = await cursor.fetchone()
    return None if row is None else str(row["id"])
```

`db/mysql_compat.py` の実装はこれらのプロトコルを継承せず、構造的部分型で満たしています。ドライバを差し替えるときは `execute` / `executemany` / `executescript` / `commit` / `rollback` / `close` という最小のインターフェースを用意するだけで、業務コードは 1 行も変わりません。ドライバ本体（aiomysql、pymysql）には型スタブがないため、`pyproject.toml` ではこの 2 パッケージに限って `ignore_missing_imports` を緩めています。`Any` はドライバ境界で止まり、業務層には漏れません。

## ライセンス

MIT。[LICENSE](LICENSE) を参照してください。
