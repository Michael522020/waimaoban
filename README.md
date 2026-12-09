# Waimaoban (外贸伴)

**English** · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md) · [Português](README.pt-BR.md) · [العربية](README.ar.md)

[![CI](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml/badge.svg)](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A local-first assistant for foreign trade and cross-border e-commerce. Your business data stays in your own MySQL instance — only model calls ever leave the machine.

## Quick start

1. Install Python 3.12 and **MySQL 8.0**, and create an empty database (e.g. `waimaoban`).
2. Run `uv sync` in the project directory.
3. Point the app at your database — via environment variables, or in `~/.waimaoban/config.json`:

   ```bash
   export WAIMAOBAN_MYSQL_HOST=127.0.0.1
   export WAIMAOBAN_MYSQL_PORT=3306
   export WAIMAOBAN_MYSQL_USER=root
   export WAIMAOBAN_MYSQL_PASSWORD=your-password
   export WAIMAOBAN_MYSQL_DATABASE=waimaoban
   ```

4. Create the admin account: `uv run waimaoban init`.
5. Start it: `uv run waimaoban run`, then open `http://127.0.0.1:8088`.
6. On the **Models** page, register an OpenAI-compatible endpoint or a local Ollama; then create an expert and start chatting.

API keys go in `secrets/` under the data directory, or in a `.env` at the project root. Never commit them. Same for the database password — don't hardcode it.

## Architecture

```mermaid
graph LR
    server[Server wiring] --> api[HTTP API]
    server --> agent[Agent runtime]
    server --> channels[Channel adapters]
    server --> cron[Scheduler]
    agent --> llm[Models]
    agent --> tools[Tools and approvals]
    agent --> kb[Knowledge base]
    cron --> agent
    channels --> agent
```

The web UI and the scheduler both run through the same agent runtime. Telegram and WeChat are adapter stubs only — no real connection is established. When a scheduled job fires, its result shows up in the notifications list on the **Scheduler** page.

## Commands

- `waimaoban init` — create the data directory, the database and the admin account.
- `waimaoban run` — start the web UI, the scheduler and the channel adapters.
- `waimaoban backup` — pack the data directory into a timestamped archive (virtualenv excluded).
- `waimaoban restore backup.zip` — restore from an archive. Archives from an unrecognized, newer version are rejected.

The data directory defaults to `~/.waimaoban`. Set `WAIMAOBAN_DATA_DIR` to move it elsewhere.

## Foreign trade & cross-border

- Expert personas ship with foreign-trade and cross-border presets.
- **Document check** reconciles a letter of credit, a commercial invoice and a bill of lading. Results are advisory only — official documents still need human review. There is no customs-system integration.
- **Cross-border** imports keyword data to build a weekly report. Any missing dimension is labelled "data unavailable for this dimension" rather than filled with invented numbers. Requests to copy a trademark or a brand logo are refused.
- **Video generation** has no key by default; both the page and the API tell you to place one at `secrets/media/video.credential`.

## FAQ

**Login fails.** Make sure `waimaoban init` has been run. Passwords must be at least 8 characters and contain both letters and digits.

**An expert never replies.** Check the endpoint and key on the **Models** page, and confirm the expert has a model bound to it.

**Scheduled jobs don't reach WeChat.** WeChat and Telegram are not actually connected yet. Look for job results in the notifications list on the **Scheduler** page.

**Table schema is behind after a restore.** `restore` replays any migrations that haven't been applied. Archives from an unknown, higher version are refused.

## Deployment

- Windows: `deploy/windows/install-task.ps1` registers a logon autostart. You'll need to confirm Task Scheduler permissions yourself.
- Linux: `deploy/systemd/waimaoban.service`.
- Docker: `deploy/docker/compose.yaml` is an experimental sample — never bake secrets into the image.

## Development & testing

Tests hit a real MySQL server; the database is never mocked. `tests/conftest.py` creates a fresh empty database per test, runs every migration, and drops it afterwards — so parallel runs don't interfere with each other.

```bash
# 1. Install dependencies, including test tooling
uv sync --extra dev

# 2. Point at a usable MySQL 8.0 (the account needs CREATE/DROP DATABASE)
export WAIMAOBAN_TEST_MYSQL_HOST=127.0.0.1
export WAIMAOBAN_TEST_MYSQL_PORT=3306
export WAIMAOBAN_TEST_MYSQL_USER=root
export WAIMAOBAN_TEST_MYSQL_PASSWORD=your-password

# 3. Run tests and static checks
uv run pytest -q                      # fast suite (slow cases deselected)
uv run pytest -m slow -q              # slow cases only, ~80s
uv run pytest -m "" -q                # everything, ~8min
uv run ruff check src tests scripts
uv run mypy            # strict, zero issues
```

GitHub Actions does the same thing: `.github/workflows/ci.yml` starts a `mysql:8.0` service container, then a `lint` job runs ruff + mypy and a `test` job runs the full pytest suite. MySQL 8 authenticates with `caching_sha2_password` by default, which requires `cryptography` — it's already in the `dev` extras.

### Slow cases

A handful of cases wait on real time or spawn real processes — a scheduled job timing out, an MCP server hanging, a subprocess booting the web server, bcrypt hashing. They're marked `@pytest.mark.slow` and **deselected by default** (`addopts = "-m 'not slow'"`), so the PR suite stays quick. `.github/workflows/nightly.yml` runs them once a day.

Add the marker to any case that waits on a real clock or spawns a process:

```python
@pytest.mark.slow
def test_call_timeout_is_told_to_the_model(...) -> None:
    ...
```

### Multi-language docs

This README exists in ten languages, linked from the switcher at the top of each file. A checker keeps them from drifting apart:

```bash
uv run python scripts/check_readme_i18n.py
```

It verifies that the switcher links to every other language (and that exactly one entry is bold — the current one), that the section structure matches, that the executable content of every code block is byte-identical across languages, that the mermaid diagrams share one node sequence, that the badges point at the same URLs, and that only the Arabic version is wrapped in `<div dir="rtl">`. Comments may be localized; commands and variable names may not. The same checks also run under `pytest` (`tests/unit/test_readme_i18n.py`), so a drift fails the build.

### Type contract

Repository signatures are written against the `Connection` / `Row` protocols in `db/types.py`, never against a driver type:

```python
from waimaoban.db.types import Connection, Row

async def get_admin_id(connection: Connection) -> str | None:
    cursor = await connection.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1")
    row = await cursor.fetchone()
    return None if row is None else str(row["id"])
```

The implementation in `db/mysql_compat.py` doesn't inherit these protocols — it satisfies them structurally. Swapping the driver only requires providing the minimal surface of `execute` / `executemany` / `executescript` / `commit` / `rollback` / `close`; no business code changes. The drivers themselves (aiomysql, pymysql) ship no type stubs, so `pyproject.toml` relaxes `ignore_missing_imports` for those two packages only — `Any` stops at the driver boundary and never leaks into business code.

## License

MIT — see [LICENSE](LICENSE).
