# Waimaoban (外贸伴)

[English](README.md) · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · **Español** · [Português](README.pt-BR.md) · [العربية](README.ar.md)

[![CI](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml/badge.svg)](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Un asistente local para el comercio exterior y el comercio electrónico transfronterizo. Tus datos de negocio se quedan en tu propia instancia de MySQL: solo las llamadas a modelos salen del equipo.

## Inicio rápido

1. Instala Python 3.12 y **MySQL 8.0**, y crea una base de datos vacía (por ejemplo `waimaoban`).
2. En el directorio del proyecto, ejecuta `uv sync`.
3. Configura la conexión a la base de datos, con variables de entorno o en `~/.waimaoban/config.json`:

   ```bash
   export WAIMAOBAN_MYSQL_HOST=127.0.0.1
   export WAIMAOBAN_MYSQL_PORT=3306
   export WAIMAOBAN_MYSQL_USER=root
   export WAIMAOBAN_MYSQL_PASSWORD=your-password
   export WAIMAOBAN_MYSQL_DATABASE=waimaoban
   ```

4. Crea la cuenta de administrador: `uv run waimaoban init`.
5. Arráncalo: `uv run waimaoban run` y abre `http://127.0.0.1:8088` en el navegador.
6. En la página **Modelos**, registra un servicio compatible con OpenAI o un Ollama local; después crea un experto y empieza a conversar.

Las claves de API van en `secrets/` del directorio de datos o en un `.env` en la raíz del proyecto. Nunca las confirmes en el repositorio. Lo mismo vale para la contraseña de la base de datos: no la escribas en el código.

## Arquitectura

```mermaid
graph LR
    server[Montaje del servicio] --> api[API web]
    server --> agent[Runtime de expertos]
    server --> channels[Adaptadores de canal]
    server --> cron[Programador]
    agent --> llm[Modelos]
    agent --> tools[Herramientas y aprobaciones]
    agent --> kb[Base de conocimiento]
    cron --> agent
    channels --> agent
```

La interfaz web y el programador pasan por el mismo runtime de expertos. Telegram y WeChat son solo interfaces de adaptador: no se establece ninguna conexión real. El resultado de una tarea programada aparece en la lista de notificaciones de la página **Programador**.

## Comandos

- `waimaoban init`: crea el directorio de datos, la base de datos y el administrador.
- `waimaoban run`: arranca la interfaz web, el programador y los adaptadores de canal.
- `waimaoban backup`: empaqueta el directorio de datos en un archivo con marca de tiempo (sin el entorno virtual).
- `waimaoban restore backup.zip`: restaura desde un archivo. Se rechazan los archivos de una versión desconocida más reciente.

El directorio de datos es `~/.waimaoban` por defecto. `WAIMAOBAN_DATA_DIR` permite moverlo.

## Comercio exterior y transfronterizo

- Los expertos incluyen personas listas para comercio exterior y transfronterizo.
- La **comprobación de documentos** concilia la carta de crédito, la factura comercial y el conocimiento de embarque. Los resultados son orientativos: los documentos oficiales requieren revisión humana. No hay integración con sistemas de aduanas.
- El apartado **transfronterizo** importa datos de palabras clave para generar un informe semanal. Cualquier dimensión que falte se marca como «sin datos para esta dimensión» en lugar de rellenarse con cifras inventadas. Se rechazan las peticiones de copiar marcas o logotipos.
- La **generación de vídeo** no trae clave por defecto; tanto la página como la API indican que se coloque en `secrets/media/video.credential`.

## Preguntas frecuentes

**El inicio de sesión falla.** Comprueba que se haya ejecutado `waimaoban init`. La contraseña debe tener al menos 8 caracteres e incluir letras y dígitos.

**Un experto no responde.** Revisa la dirección y la clave en la página **Modelos**, y confirma que el experto tenga un modelo asociado.

**Las tareas programadas no llegan a WeChat.** WeChat y Telegram todavía no están conectados de verdad. Consulta la lista de notificaciones de la página **Programador**.

**El esquema de tablas está desfasado tras restaurar.** `restore` aplica las migraciones pendientes. Se rechazan los archivos de una versión desconocida superior.

## Despliegue

- Windows: `deploy/windows/install-task.ps1` registra el inicio automático al iniciar sesión. Debes comprobar tú mismo los permisos del Programador de tareas.
- Linux: `deploy/systemd/waimaoban.service`.
- Docker: `deploy/docker/compose.yaml` es un ejemplo experimental; no incrustes claves en la imagen.

## Desarrollo y pruebas

Las pruebas van contra un MySQL real; la base de datos nunca se simula. `tests/conftest.py` crea una base vacía por prueba, aplica todas las migraciones y la borra al terminar, así que las ejecuciones en paralelo no se estorban.

```bash
# 1. Instala las dependencias, incluidas las herramientas de prueba
uv sync --extra dev

# 2. Apunta a un MySQL 8.0 utilizable (la cuenta necesita CREATE/DROP DATABASE)
export WAIMAOBAN_TEST_MYSQL_HOST=127.0.0.1
export WAIMAOBAN_TEST_MYSQL_PORT=3306
export WAIMAOBAN_TEST_MYSQL_USER=root
export WAIMAOBAN_TEST_MYSQL_PASSWORD=your-password

# 3. Ejecuta las pruebas y las comprobaciones estáticas
uv run pytest -q                      # suite rápida (slow deseleccionado por defecto)
uv run pytest -m slow -q              # solo slow, ~80 s
uv run pytest -m "" -q                # todo, ~8 min
uv run ruff check src tests scripts
uv run mypy            # strict, sin incidencias
```

GitHub Actions hace lo mismo: `.github/workflows/ci.yml` levanta un contenedor de servicio `mysql:8.0`; el trabajo `lint` ejecuta ruff y mypy, y el trabajo `test` toda la suite de pytest. MySQL 8 se autentica por defecto con `caching_sha2_password`, que requiere `cryptography`: ya está en los extras `dev`.

### Casos lentos

Algunos casos esperan tiempo real o lanzan procesos reales: una tarea programada que agota el tiempo, un servidor MCP que se cuelga, un subproceso que arranca el servidor web, un hash bcrypt. Llevan `@pytest.mark.slow` y están **deseleccionados por defecto** (`addopts = "-m 'not slow'"`), para que la suite de PR siga siendo rápida. `.github/workflows/nightly.yml` los ejecuta una vez al día.

Cualquier caso que espere un reloj real o lance un proceso lleva el marcador:

```python
@pytest.mark.slow
def test_call_timeout_is_told_to_the_model(...) -> None:
    ...
```

### Documentación multilingüe

Este README existe en diez idiomas, enlazados entre sí desde el selector de la parte superior de cada archivo. Un verificador evita que se desincronicen:

```bash
uv run python scripts/check_readme_i18n.py
```

Comprueba que el selector apunte a todos los demás idiomas (y que haya exactamente una entrada en negrita: el idioma actual), que la estructura de secciones coincida, que el contenido ejecutable de cada bloque de código sea idéntico carácter a carácter entre idiomas, que los diagramas mermaid compartan la misma secuencia de nodos, que las insignias apunten a las mismas URL y que solo la versión árabe esté envuelta en `<div dir="rtl">`. Los comentarios pueden traducirse; los comandos y los nombres de variables no. Las mismas comprobaciones se ejecutan también bajo `pytest` (`tests/unit/test_readme_i18n.py`), así que cualquier divergencia detiene la compilación.

### Contrato de tipos

Las firmas del repositorio de datos se escriben contra los protocolos `Connection` / `Row` de `db/types.py`, nunca contra un tipo de controlador:

```python
from waimaoban.db.types import Connection, Row

async def get_admin_id(connection: Connection) -> str | None:
    cursor = await connection.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1")
    row = await cursor.fetchone()
    return None if row is None else str(row["id"])
```

La implementación de `db/mysql_compat.py` no hereda de esos protocolos: los cumple estructuralmente. Cambiar de controlador solo exige la superficie mínima `execute` / `executemany` / `executescript` / `commit` / `rollback` / `close`, sin tocar una línea de código de negocio. Los propios controladores (aiomysql, pymysql) no traen stubs de tipos, así que `pyproject.toml` relaja `ignore_missing_imports` solo para esos dos paquetes: `Any` se detiene en la frontera del controlador y no se filtra al código de negocio.

## Licencia

MIT: consulta [LICENSE](LICENSE).
