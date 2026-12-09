# Waimaoban (外贸伴)

[English](README.md) · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md) · **Português** · [العربية](README.ar.md)

[![CI](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml/badge.svg)](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Um assistente local para comércio exterior e e-commerce transfronteiriço. Seus dados de negócio ficam na sua própria instância de MySQL — só as chamadas de modelo saem da máquina.

## Início rápido

1. Instale Python 3.12 e **MySQL 8.0** e crie um banco vazio (por exemplo `waimaoban`).
2. No diretório do projeto, execute `uv sync`.
3. Configure a conexão com o banco — por variáveis de ambiente ou em `~/.waimaoban/config.json`:

   ```bash
   export WAIMAOBAN_MYSQL_HOST=127.0.0.1
   export WAIMAOBAN_MYSQL_PORT=3306
   export WAIMAOBAN_MYSQL_USER=root
   export WAIMAOBAN_MYSQL_PASSWORD=your-password
   export WAIMAOBAN_MYSQL_DATABASE=waimaoban
   ```

4. Crie a conta de administrador: `uv run waimaoban init`.
5. Inicie: `uv run waimaoban run` e abra `http://127.0.0.1:8088` no navegador.
6. Na página **Modelos**, cadastre um serviço compatível com OpenAI ou um Ollama local; depois crie um especialista e comece a conversar.

As chaves de API ficam em `secrets/` no diretório de dados ou em um `.env` na raiz do projeto. Nunca faça commit delas. O mesmo vale para a senha do banco: não a escreva no código.

## Arquitetura

```mermaid
graph LR
    server[Montagem do serviço] --> api[API web]
    server --> agent[Runtime dos especialistas]
    server --> channels[Adaptadores de canal]
    server --> cron[Agendador]
    agent --> llm[Modelos]
    agent --> tools[Ferramentas e aprovações]
    agent --> kb[Base de conhecimento]
    cron --> agent
    channels --> agent
```

A interface web e o agendador passam pelo mesmo runtime de especialistas. Telegram e WeChat são apenas interfaces de adaptador — nenhuma conexão real é estabelecida. O resultado de uma tarefa agendada aparece na lista de notificações da página **Agendador**.

## Comandos

- `waimaoban init` — cria o diretório de dados, o banco e o administrador.
- `waimaoban run` — inicia a interface web, o agendador e os adaptadores de canal.
- `waimaoban backup` — empacota o diretório de dados em um arquivo com data e hora (sem o ambiente virtual).
- `waimaoban restore backup.zip` — restaura a partir de um arquivo. Arquivos de uma versão desconhecida mais nova são recusados.

O diretório de dados é `~/.waimaoban` por padrão. `WAIMAOBAN_DATA_DIR` permite mudá-lo de lugar.

## Comércio exterior e transfronteiriço

- Os especialistas já vêm com personas de comércio exterior e de operação transfronteiriça.
- A **verificação de documentos** concilia carta de crédito, fatura comercial e conhecimento de embarque. Os resultados são orientativos: documentos oficiais precisam de revisão humana. Não há integração com sistemas de alfândega.
- A parte **transfronteiriça** importa dados de palavras-chave para gerar um relatório semanal. Qualquer dimensão ausente é marcada como “sem dados para esta dimensão” em vez de ser preenchida com números inventados. Pedidos para copiar marcas ou logotipos são recusados.
- A **geração de vídeo** não tem chave por padrão; tanto a página quanto a API orientam a colocá-la em `secrets/media/video.credential`.

## Perguntas frequentes

**O login falha.** Verifique se `waimaoban init` já foi executado. A senha precisa ter pelo menos 8 caracteres, com letras e números.

**Um especialista não responde.** Confira o endereço e a chave na página **Modelos** e se há um modelo vinculado ao especialista.

**Tarefas agendadas não chegam ao WeChat.** WeChat e Telegram ainda não estão realmente conectados. Veja a lista de notificações da página **Agendador**.

**O esquema das tabelas está atrasado após uma restauração.** `restore` aplica as migrações pendentes. Arquivos de uma versão desconhecida superior são recusados.

## Implantação

- Windows: `deploy/windows/install-task.ps1` registra a inicialização automática ao entrar no sistema. Você mesmo precisa confirmar as permissões do Agendador de Tarefas.
- Linux: `deploy/systemd/waimaoban.service`.
- Docker: `deploy/docker/compose.yaml` é um exemplo experimental — nunca embuta chaves na imagem.

## Desenvolvimento e testes

Os testes rodam contra um MySQL real; o banco nunca é simulado. O `tests/conftest.py` cria um banco vazio por teste, aplica todas as migrações e o apaga no final — execuções em paralelo não interferem entre si.

```bash
# 1. Instale as dependências, incluindo as ferramentas de teste
uv sync --extra dev

# 2. Aponte para um MySQL 8.0 utilizável (a conta precisa de CREATE/DROP DATABASE)
export WAIMAOBAN_TEST_MYSQL_HOST=127.0.0.1
export WAIMAOBAN_TEST_MYSQL_PORT=3306
export WAIMAOBAN_TEST_MYSQL_USER=root
export WAIMAOBAN_TEST_MYSQL_PASSWORD=your-password

# 3. Rode os testes e as verificações estáticas
uv run pytest -q                      # suíte rápida (slow desmarcado por padrão)
uv run pytest -m slow -q              # apenas slow, ~80 s
uv run pytest -m "" -q                # tudo, ~8 min
uv run ruff check src tests scripts
uv run mypy            # strict, sem apontamentos
```

O GitHub Actions faz o mesmo: `.github/workflows/ci.yml` sobe um contêiner de serviço `mysql:8.0`; o job `lint` roda ruff e mypy, e o job `test` roda toda a suíte do pytest. O MySQL 8 autentica por padrão com `caching_sha2_password`, que exige `cryptography` — já incluído nos extras `dev`.

### Casos lentos

Alguns casos esperam tempo real ou sobem processos reais: uma tarefa agendada que estoura o tempo, um servidor MCP que trava, um subprocesso que inicia o servidor web, um hash bcrypt. Eles têm `@pytest.mark.slow` e são **desmarcados por padrão** (`addopts = "-m 'not slow'"`), para a suíte de PR continuar rápida. O `.github/workflows/nightly.yml` roda eles uma vez por dia.

Qualquer caso que espere um relógio real ou suba um processo recebe o marcador:

```python
@pytest.mark.slow
def test_call_timeout_is_told_to_the_model(...) -> None:
    ...
```

### Documentação multilíngue

Este README existe em dez idiomas, interligados pelo seletor no topo de cada arquivo. Um verificador evita que eles se desalinhem:

```bash
uv run python scripts/check_readme_i18n.py
```

Ele verifica se o seletor aponta para todos os demais idiomas (e se há exatamente uma entrada em negrito — a do idioma atual), se a estrutura de seções coincide, se o conteúdo executável de cada bloco de código é idêntico caractere a caractere entre os idiomas, se os diagramas mermaid compartilham a mesma sequência de nós, se os badges apontam para as mesmas URLs e se apenas a versão árabe está envolvida em `<div dir="rtl">`. Comentários podem ser traduzidos; comandos e nomes de variáveis não. As mesmas checagens também rodam sob o `pytest` (`tests/unit/test_readme_i18n.py`), então qualquer desvio barra a compilação.

### Contrato de tipos

As assinaturas da camada de repositório são escritas contra os protocolos `Connection` / `Row` de `db/types.py`, nunca contra um tipo de driver:

```python
from waimaoban.db.types import Connection, Row

async def get_admin_id(connection: Connection) -> str | None:
    cursor = await connection.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1")
    row = await cursor.fetchone()
    return None if row is None else str(row["id"])
```

A implementação em `db/mysql_compat.py` não herda desses protocolos: ela os satisfaz estruturalmente. Trocar de driver exige apenas a superfície mínima `execute` / `executemany` / `executescript` / `commit` / `rollback` / `close`, sem mexer em uma linha do código de negócio. Os próprios drivers (aiomysql, pymysql) não trazem stubs de tipo, então o `pyproject.toml` afrouxa `ignore_missing_imports` apenas para esses dois pacotes — o `Any` para na fronteira do driver e não vaza para o código de negócio.

## Licença

MIT — veja [LICENSE](LICENSE).
