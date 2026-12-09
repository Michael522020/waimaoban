# Waimaoban (外贸伴)

[English](README.md) · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · **Deutsch** · [Français](README.fr.md) · [Español](README.es.md) · [Português](README.pt-BR.md) · [العربية](README.ar.md)

[![CI](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml/badge.svg)](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Ein lokal betriebener Assistent für Außenhandel und grenzüberschreitenden E-Commerce. Ihre Geschäftsdaten bleiben in Ihrer eigenen MySQL-Instanz — nur Modellaufrufe verlassen den Rechner.

## Schnellstart

1. Python 3.12 und **MySQL 8.0** installieren und eine leere Datenbank anlegen (z. B. `waimaoban`).
2. Im Projektverzeichnis `uv sync` ausführen.
3. Datenbankverbindung konfigurieren — über Umgebungsvariablen oder in `~/.waimaoban/config.json`:

   ```bash
   export WAIMAOBAN_MYSQL_HOST=127.0.0.1
   export WAIMAOBAN_MYSQL_PORT=3306
   export WAIMAOBAN_MYSQL_USER=root
   export WAIMAOBAN_MYSQL_PASSWORD=your-password
   export WAIMAOBAN_MYSQL_DATABASE=waimaoban
   ```

4. Administratorkonto anlegen: `uv run waimaoban init`.
5. Starten: `uv run waimaoban run`, dann `http://127.0.0.1:8088` im Browser öffnen.
6. Auf der Seite **Modelle** einen OpenAI-kompatiblen Dienst oder ein lokales Ollama eintragen, danach einen Experten anlegen und loschatten.

API-Schlüssel gehören nach `secrets/` im Datenverzeichnis oder in eine `.env` im Projektstamm. Niemals committen. Dasselbe gilt für das Datenbankpasswort — nicht fest im Code hinterlegen.

## Architektur

```mermaid
graph LR
    server[Dienstzusammenbau] --> api[Web-API]
    server --> agent[Experten-Laufzeit]
    server --> channels[Kanal-Adapter]
    server --> cron[Scheduler]
    agent --> llm[Modelle]
    agent --> tools[Werkzeuge und Freigaben]
    agent --> kb[Wissensbasis]
    cron --> agent
    channels --> agent
```

Weboberfläche und Scheduler laufen beide über dieselbe Experten-Laufzeit. Telegram und WeChat sind reine Adapter-Schnittstellen — es wird keine echte Verbindung aufgebaut. Fällige Ergebnisse landen in der Benachrichtigungsliste auf der Seite **Scheduler**.

## Befehle

- `waimaoban init` — Datenverzeichnis, Datenbank und Administrator anlegen.
- `waimaoban run` — Weboberfläche, Scheduler und Kanal-Adapter starten.
- `waimaoban backup` — das Datenverzeichnis in ein Archiv mit Zeitstempel packen (ohne virtuelle Umgebung).
- `waimaoban restore backup.zip` — aus einem Archiv wiederherstellen. Archive einer unbekannten, neueren Version werden abgelehnt.

Das Datenverzeichnis liegt standardmäßig unter `~/.waimaoban`. Mit `WAIMAOBAN_DATA_DIR` lässt es sich verlegen.

## Außenhandel und Cross-Border

- Für Experten gibt es fertige Personas für Außenhandel und Cross-Border.
- Die **Dokumentenprüfung** stimmt Akkreditiv, Handelsrechnung und Konnossement miteinander ab. Die Ergebnisse sind Hinweise — offizielle Dokumente müssen manuell geprüft werden. Eine Anbindung an Zollsysteme gibt es nicht.
- **Cross-Border** importiert Keyword-Daten und erzeugt daraus einen Wochenbericht. Fehlende Dimensionen werden als „keine Daten für diese Dimension“ ausgewiesen statt mit erfundenen Zahlen gefüllt. Anfragen zum Kopieren von Marken oder Logos werden abgelehnt.
- Die **Videogenerierung** hat standardmäßig keinen Schlüssel; Seite und API weisen beide darauf hin, einen unter `secrets/media/video.credential` abzulegen.

## Häufige Fragen

**Die Anmeldung schlägt fehl.** Prüfen Sie, ob `waimaoban init` gelaufen ist. Passwörter brauchen mindestens 8 Zeichen und müssen Buchstaben und Ziffern enthalten.

**Ein Experte antwortet nicht.** Prüfen Sie Adresse und Schlüssel auf der Seite **Modelle** und ob dem Experten ein Modell zugeordnet ist.

**Geplante Aufgaben erreichen WeChat nicht.** WeChat und Telegram sind noch nicht wirklich angebunden. Die Ergebnisse stehen in der Benachrichtigungsliste auf der Seite **Scheduler**.

**Nach einer Wiederherstellung ist das Tabellenschema veraltet.** `restore` führt noch nicht angewandte Migrationen aus. Archive einer unbekannten, höheren Version werden abgelehnt.

## Bereitstellung

- Windows: `deploy/windows/install-task.ps1` registriert einen Autostart bei der Anmeldung. Die Rechte der Aufgabenplanung müssen Sie selbst prüfen.
- Linux: `deploy/systemd/waimaoban.service`.
- Docker: `deploy/docker/compose.yaml` ist ein experimentelles Beispiel — niemals Schlüssel ins Image backen.

## Entwicklung und Tests

Tests laufen gegen ein echtes MySQL; die Datenbank wird nicht gemockt. `tests/conftest.py` legt pro Test eine frische leere Datenbank an, spielt alle Migrationen ein und löscht sie danach wieder — parallele Läufe stören sich daher nicht.

```bash
# 1. Abhängigkeiten installieren (inklusive Testwerkzeuge)
uv sync --extra dev

# 2. Auf ein nutzbares MySQL 8.0 zeigen (das Konto braucht CREATE/DROP DATABASE)
export WAIMAOBAN_TEST_MYSQL_HOST=127.0.0.1
export WAIMAOBAN_TEST_MYSQL_PORT=3306
export WAIMAOBAN_TEST_MYSQL_USER=root
export WAIMAOBAN_TEST_MYSQL_PASSWORD=your-password

# 3. Tests und statische Prüfungen ausführen
uv run pytest -q                      # schnelle Suite (slow standardmäßig abgewählt)
uv run pytest -m slow -q              # nur slow, ca. 80 s
uv run pytest -m "" -q                # alles, ca. 8 min
uv run ruff check src tests scripts
uv run mypy            # strict, keine Befunde
```

GitHub Actions macht dasselbe: `.github/workflows/ci.yml` startet einen `mysql:8.0`-Servicecontainer, danach führt der `lint`-Job ruff und mypy aus, der `test`-Job die komplette pytest-Suite. MySQL 8 authentifiziert standardmäßig über `caching_sha2_password`, was `cryptography` voraussetzt — liegt bereits in den `dev`-Extras.

### Langsame Testfälle

Einige Fälle warten auf echte Zeit oder starten echte Prozesse: ein Zeitplan-Task läuft in den Timeout, ein MCP-Server hängt, ein Subprozess fährt den Webserver hoch, bcrypt-Hashing. Sie tragen `@pytest.mark.slow` und werden **standardmäßig abgewählt** (`addopts = "-m 'not slow'"`), damit die PR-Suite schnell bleibt. `.github/workflows/nightly.yml` führt sie täglich aus.

Jeder Fall, der auf eine echte Uhr wartet oder einen Prozess startet, bekommt den Marker:

```python
@pytest.mark.slow
def test_call_timeout_is_told_to_the_model(...) -> None:
    ...
```

### Mehrsprachige Dokumentation

Diese README gibt es in zehn Sprachen, verknüpft über die Sprachumschalter oben in jeder Datei. Ein Prüfskript hält sie zusammen:

```bash
uv run python scripts/check_readme_i18n.py
```

Geprüft wird: Der Umschalter verlinkt auf jede andere Sprache (und genau ein Eintrag ist fett — der aktuelle), die Abschnittsstruktur stimmt überein, der ausführbare Inhalt jedes Codeblocks ist über die Sprachen hinweg zeichengleich, die mermaid-Diagramme teilen dieselbe Knotenfolge, die Badge-URLs sind einheitlich, und nur die arabische Fassung ist in `<div dir="rtl">` eingeschlossen. Kommentare dürfen übersetzt sein, Befehle und Variablennamen nicht. Dieselben Prüfungen laufen auch unter `pytest` (`tests/unit/test_readme_i18n.py`), sodass eine Abweichung den Build stoppt.

### Typvertrag

Repository-Signaturen werden gegen die Protokolle `Connection` / `Row` aus `db/types.py` geschrieben, nie gegen einen Treibertyp:

```python
from waimaoban.db.types import Connection, Row

async def get_admin_id(connection: Connection) -> str | None:
    cursor = await connection.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1")
    row = await cursor.fetchone()
    return None if row is None else str(row["id"])
```

Die Implementierung in `db/mysql_compat.py` erbt nicht von diesen Protokollen, sondern erfüllt sie strukturell. Ein Treiberwechsel erfordert nur die minimale Oberfläche aus `execute` / `executemany` / `executescript` / `commit` / `rollback` / `close`; am Geschäftscode ändert sich keine Zeile. Die Treiber selbst (aiomysql, pymysql) liefern keine Typstubs, deshalb lockert `pyproject.toml` `ignore_missing_imports` nur für diese beiden Pakete — `Any` endet an der Treibergrenze und sickert nicht in den Geschäftscode.

## Lizenz

MIT — siehe [LICENSE](LICENSE).
