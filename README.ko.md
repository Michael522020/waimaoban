# Waimaoban (外贸伴)

[English](README.md) · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · **한국어** · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md) · [Português](README.pt-BR.md) · [العربية](README.ar.md)

[![CI](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml/badge.svg)](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

로컬에서 완결되는 무역·크로스보더 전자상거래 어시스턴트입니다. 업무 데이터는 사용자의 MySQL에 그대로 남고, 외부로 나가는 것은 모델 호출뿐입니다.

## 빠른 시작

1. Python 3.12와 **MySQL 8.0**을 설치하고 빈 데이터베이스를 하나 만듭니다(예: `waimaoban`).
2. 프로젝트 디렉터리에서 `uv sync`를 실행합니다.
3. 데이터베이스 연결을 설정합니다(환경 변수 또는 `~/.waimaoban/config.json`):

   ```bash
   export WAIMAOBAN_MYSQL_HOST=127.0.0.1
   export WAIMAOBAN_MYSQL_PORT=3306
   export WAIMAOBAN_MYSQL_USER=root
   export WAIMAOBAN_MYSQL_PASSWORD=your-password
   export WAIMAOBAN_MYSQL_DATABASE=waimaoban
   ```

4. 관리자를 만듭니다: `uv run waimaoban init`.
5. 실행합니다: `uv run waimaoban run`. 브라우저에서 `http://127.0.0.1:8088`을 엽니다.
6. **모델** 화면에서 OpenAI 호환 서비스나 로컬 Ollama를 등록한 뒤, 전문가를 만들고 대화를 시작합니다.

API 키는 데이터 디렉터리의 `secrets/` 또는 프로젝트 루트의 `.env`에 두십시오. 저장소에 커밋하면 안 됩니다. 데이터베이스 비밀번호도 마찬가지로 코드에 직접 쓰지 마십시오.

## 아키텍처

```mermaid
graph LR
    server[서비스 조립] --> api[웹 API]
    server --> agent[전문가 실행 환경]
    server --> channels[채널 어댑터]
    server --> cron[스케줄러]
    agent --> llm[모델]
    agent --> tools[도구와 승인]
    agent --> kb[지식 베이스]
    cron --> agent
    channels --> agent
```

웹 화면과 스케줄러는 모두 같은 전문가 실행 환경으로 들어갑니다. Telegram과 WeChat은 채널 어댑터의 인터페이스만 남아 있고 실제 연결은 맺지 않습니다. 예약이 실행된 결과는 **스케줄러** 화면의 알림 목록에 기록됩니다.

## 명령어

- `waimaoban init` — 데이터 디렉터리, 데이터베이스, 관리자를 만듭니다.
- `waimaoban run` — 웹 화면, 스케줄러, 채널 어댑터를 시작합니다.
- `waimaoban backup` — 데이터 디렉터리를 타임스탬프가 붙은 압축 파일로 묶습니다(가상 환경은 제외).
- `waimaoban restore backup.zip` — 압축 파일에서 복원합니다. 버전을 알아볼 수 없거나 더 높은 버전의 압축 파일은 거부합니다.

데이터 디렉터리의 기본값은 `~/.waimaoban`입니다. `WAIMAOBAN_DATA_DIR`로 다른 위치를 지정할 수 있습니다.

## 무역과 크로스보더

- 전문가에는 무역용·크로스보더용 페르소나가 기본으로 들어 있습니다.
- **서류 검토**는 신용장, 상업 송장, 선하증권을 서로 대사합니다. 결과는 참고용이며 공식 서류는 사람이 다시 확인해야 합니다. 통관 시스템과는 연동하지 않습니다.
- **크로스보더**는 키워드 데이터를 가져와 주간 보고서를 만듭니다. 빠진 항목은 "이 항목의 데이터 없음"으로 표시하며 숫자를 지어내지 않습니다. 상표나 로고 복사를 요구하는 요청은 거부합니다.
- **영상 생성**은 기본적으로 키가 없습니다. 화면과 API 모두 `secrets/media/video.credential`에 키를 두라고 안내합니다.

## 자주 묻는 질문

**로그인이 안 됩니다.** `waimaoban init`을 실행했는지 먼저 확인하십시오. 비밀번호는 8자 이상이면서 영문과 숫자를 모두 포함해야 합니다.

**전문가가 답하지 않습니다.** **모델** 화면에서 주소와 키를 확인하고, 전문가에 모델이 연결되어 있는지 확인하십시오.

**예약 작업 결과가 WeChat으로 오지 않습니다.** WeChat과 Telegram은 아직 실제로 연결되어 있지 않습니다. **스케줄러** 화면의 알림 목록을 확인하십시오.

**복원 후 테이블 구조가 뒤처져 있습니다.** `restore`는 아직 적용되지 않은 마이그레이션을 이어서 실행합니다. 알 수 없는 더 높은 버전의 압축 파일은 거부합니다.

## 배포

- Windows: `deploy/windows/install-task.ps1`이 로그온 시 자동 시작을 등록합니다. 작업 스케줄러 권한은 직접 확인해야 합니다.
- Linux: `deploy/systemd/waimaoban.service`.
- Docker: `deploy/docker/compose.yaml`은 실험용 예시입니다. 이미지에 키를 넣지 마십시오.

## 개발과 테스트

테스트는 실제 MySQL에 붙고 데이터베이스를 모킹하지 않습니다. `tests/conftest.py`가 테스트마다 빈 데이터베이스를 만들고 모든 마이그레이션을 실행한 뒤 끝나면 삭제하므로, 병렬로 돌려도 서로 간섭하지 않습니다.

```bash
# 1. 의존성 설치(테스트 도구 포함)
uv sync --extra dev

# 2. 사용 가능한 MySQL 8.0 지정(계정에 CREATE/DROP DATABASE 권한 필요)
export WAIMAOBAN_TEST_MYSQL_HOST=127.0.0.1
export WAIMAOBAN_TEST_MYSQL_PORT=3306
export WAIMAOBAN_TEST_MYSQL_USER=root
export WAIMAOBAN_TEST_MYSQL_PASSWORD=your-password

# 3. 테스트와 정적 검사 실행
uv run pytest -q                      # 빠른 스위트(slow는 기본 제외)
uv run pytest -m slow -q              # slow만, 약 80초
uv run pytest -m "" -q                # 전체, 약 8분
uv run ruff check src tests scripts
uv run mypy            # strict, 지적 0건
```

GitHub Actions도 같은 방식으로 돌립니다. `.github/workflows/ci.yml`이 `mysql:8.0` service 컨테이너를 띄우고, `lint` 작업이 ruff와 mypy를, `test` 작업이 pytest 전체를 실행합니다. MySQL 8의 기본 인증인 `caching_sha2_password`에는 `cryptography`가 필요하므로 `dev` 의존성에 넣어 두었습니다.

### 느린 테스트 케이스

일부 케이스는 실제 시간 대기와 실제 프로세스 실행을 포함합니다: 예약 작업 타임아웃, MCP 서버 행, 서브프로세스로 웹 서버 기동, bcrypt 해시. 이들은 `@pytest.mark.slow`를 달아 **기본 실행에서 제외**합니다(`addopts = "-m 'not slow'"`). PR 스위트를 빠르게 유지하기 위함입니다. `.github/workflows/nightly.yml`이 하루 한 번 실행합니다.

실제 시계 대기나 프로세스 실행이 필요한 케이스에는 이 마커를 붙이십시오:

```python
@pytest.mark.slow
def test_call_timeout_is_told_to_the_model(...) -> None:
    ...
```

### 여러 언어 문서

이 README는 10개 언어로 제공되며, 각 파일 상단의 전환 막대에서 서로 이동할 수 있습니다. 어긋남을 막기 위해 검사기를 두었습니다:

```bash
uv run python scripts/check_readme_i18n.py
```

검사 항목은 전환 막대가 모든 언어로 연결되는지(그리고 굵게 표시된 항목이 현재 언어 하나뿐인지), 장 구조가 일치하는지, 코드 블록의 실행 가능한 내용이 언어 간에 완전히 동일한지, mermaid 다이어그램의 노드 순서가 일치하는지, 배지 URL이 통일되어 있는지, 그리고 아랍어판만 `<div dir="rtl">`로 감싸져 있는지입니다. 주석은 번역해도 되지만 명령과 변수 이름은 한 글자라도 달라지면 안 됩니다. 같은 검사는 `pytest`에도 포함되어 있습니다(`tests/unit/test_readme_i18n.py`). 어긋남이 생기면 빌드가 막힙니다.

### 타입 규약

리포지터리 계층의 시그니처는 드라이버 타입이 아니라 `db/types.py`의 `Connection` / `Row` 프로토콜로 작성합니다:

```python
from waimaoban.db.types import Connection, Row

async def get_admin_id(connection: Connection) -> str | None:
    cursor = await connection.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1")
    row = await cursor.fetchone()
    return None if row is None else str(row["id"])
```

`db/mysql_compat.py`의 구현은 이 프로토콜을 상속하지 않고 구조적 타이핑으로 만족합니다. 드라이버를 바꿀 때는 `execute` / `executemany` / `executescript` / `commit` / `rollback` / `close`라는 최소 인터페이스만 제공하면 되고, 업무 코드는 한 줄도 바뀌지 않습니다. 드라이버 자체(aiomysql, pymysql)에는 타입 스텁이 없으므로 `pyproject.toml`에서 이 두 패키지에 한해 `ignore_missing_imports`를 풀어 두었습니다. `Any`는 드라이버 경계에서 멈추고 업무 계층으로 새지 않습니다.

## 라이선스

MIT. [LICENSE](LICENSE)를 참고하십시오.
