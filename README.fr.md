# Waimaoban (外贸伴)

[English](README.md) · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Deutsch](README.de.md) · **Français** · [Español](README.es.md) · [Português](README.pt-BR.md) · [العربية](README.ar.md)

[![CI](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml/badge.svg)](https://github.com/Michael522020/waimaoban/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Un assistant local pour le commerce international et l'e-commerce transfrontalier. Vos données métier restent dans votre propre instance MySQL — seuls les appels aux modèles quittent la machine.

## Démarrage rapide

1. Installer Python 3.12 et **MySQL 8.0**, puis créer une base vide (par exemple `waimaoban`).
2. Dans le répertoire du projet, lancer `uv sync`.
3. Configurer la connexion à la base — par variables d'environnement, ou dans `~/.waimaoban/config.json` :

   ```bash
   export WAIMAOBAN_MYSQL_HOST=127.0.0.1
   export WAIMAOBAN_MYSQL_PORT=3306
   export WAIMAOBAN_MYSQL_USER=root
   export WAIMAOBAN_MYSQL_PASSWORD=your-password
   export WAIMAOBAN_MYSQL_DATABASE=waimaoban
   ```

4. Créer le compte administrateur : `uv run waimaoban init`.
5. Démarrer : `uv run waimaoban run`, puis ouvrir `http://127.0.0.1:8088` dans le navigateur.
6. Sur la page **Modèles**, enregistrer un service compatible OpenAI ou un Ollama local, puis créer un expert et commencer à dialoguer.

Les clés d'API vont dans `secrets/` du répertoire de données, ou dans un `.env` à la racine du projet. Ne les validez jamais dans le dépôt. Idem pour le mot de passe de la base — ne le codez pas en dur.

## Architecture

```mermaid
graph LR
    server[Assemblage du service] --> api[API web]
    server --> agent[Runtime des experts]
    server --> channels[Adaptateurs de canaux]
    server --> cron[Planificateur]
    agent --> llm[Modèles]
    agent --> tools[Outils et approbations]
    agent --> kb[Base de connaissances]
    cron --> agent
    channels --> agent
```

L'interface web et le planificateur passent par le même runtime d'experts. Telegram et WeChat ne sont que des interfaces d'adaptateur — aucune connexion réelle n'est établie. Le résultat d'une tâche planifiée arrive dans la liste des notifications de la page **Planificateur**.

## Commandes

- `waimaoban init` — crée le répertoire de données, la base et l'administrateur.
- `waimaoban run` — démarre l'interface web, le planificateur et les adaptateurs de canaux.
- `waimaoban backup` — archive le répertoire de données dans un fichier horodaté (environnement virtuel exclu).
- `waimaoban restore backup.zip` — restaure depuis une archive. Les archives d'une version inconnue plus récente sont refusées.

Le répertoire de données vaut `~/.waimaoban` par défaut. `WAIMAOBAN_DATA_DIR` permet de le déplacer.

## Commerce international et transfrontalier

- Les experts disposent de personas prêtes à l'emploi pour le commerce international et le transfrontalier.
- La **vérification des documents** rapproche la lettre de crédit, la facture commerciale et le connaissement. Les résultats sont indicatifs : les documents officiels doivent être relus par un humain. Aucune intégration avec les systèmes douaniers.
- Le volet **transfrontalier** importe des données de mots-clés pour produire un rapport hebdomadaire. Toute dimension manquante est signalée comme « données indisponibles pour cette dimension » plutôt que comblée par des chiffres inventés. Les demandes de copie de marque ou de logo sont refusées.
- La **génération de vidéos** n'a pas de clé par défaut ; la page comme l'API indiquent de la placer dans `secrets/media/video.credential`.

## Questions fréquentes

**La connexion échoue.** Vérifiez que `waimaoban init` a bien été exécuté. Le mot de passe doit faire au moins 8 caractères et contenir lettres et chiffres.

**Un expert ne répond pas.** Contrôlez l'adresse et la clé sur la page **Modèles**, et vérifiez qu'un modèle est bien associé à l'expert.

**Les tâches planifiées n'arrivent pas sur WeChat.** WeChat et Telegram ne sont pas encore réellement connectés. Consultez la liste des notifications de la page **Planificateur**.

**Le schéma des tables est en retard après une restauration.** `restore` rejoue les migrations non appliquées. Les archives d'une version inconnue plus élevée sont refusées.

## Déploiement

- Windows : `deploy/windows/install-task.ps1` enregistre un démarrage automatique à l'ouverture de session. À vous de vérifier les droits du Planificateur de tâches.
- Linux : `deploy/systemd/waimaoban.service`.
- Docker : `deploy/docker/compose.yaml` est un exemple expérimental — n'intégrez jamais de clés dans l'image.

## Développement et tests

Les tests attaquent un vrai MySQL ; la base n'est jamais simulée. `tests/conftest.py` crée une base vide par test, applique toutes les migrations, puis la supprime — des exécutions parallèles ne se gênent donc pas.

```bash
# 1. Installer les dépendances, outils de test compris
uv sync --extra dev

# 2. Pointer vers un MySQL 8.0 utilisable (le compte doit avoir CREATE/DROP DATABASE)
export WAIMAOBAN_TEST_MYSQL_HOST=127.0.0.1
export WAIMAOBAN_TEST_MYSQL_PORT=3306
export WAIMAOBAN_TEST_MYSQL_USER=root
export WAIMAOBAN_TEST_MYSQL_PASSWORD=your-password

# 3. Lancer les tests et les vérifications statiques
uv run pytest -q                      # suite rapide (slow désélectionné par défaut)
uv run pytest -m slow -q              # slow uniquement, ~80 s
uv run pytest -m "" -q                # tout, ~8 min
uv run ruff check src tests scripts
uv run mypy            # strict, aucun problème
```

GitHub Actions fait de même : `.github/workflows/ci.yml` démarre un conteneur de service `mysql:8.0`, puis le job `lint` lance ruff et mypy, le job `test` toute la suite pytest. MySQL 8 s'authentifie par défaut avec `caching_sha2_password`, ce qui exige `cryptography` — déjà présent dans les extras `dev`.

### Cas lents

Quelques cas attendent un temps réel ou lancent de vrais processus : une tâche planifiée qui expire, un serveur MCP qui se bloque, un sous-processus qui démarre le serveur web, un hachage bcrypt. Ils portent `@pytest.mark.slow` et sont **désélectionnés par défaut** (`addopts = "-m 'not slow'"`), pour que la suite de PR reste rapide. `.github/workflows/nightly.yml` les exécute une fois par jour.

Tout cas qui attend une horloge réelle ou lance un processus reçoit le marqueur :

```python
@pytest.mark.slow
def test_call_timeout_is_told_to_the_model(...) -> None:
    ...
```

### Documentation multilingue

Ce README existe en dix langues, reliées entre elles par le sélecteur en haut de chaque fichier. Un script de vérification les empêche de diverger :

```bash
uv run python scripts/check_readme_i18n.py
```

Il vérifie que le sélecteur pointe vers toutes les autres langues (et qu'une seule entrée est en gras — celle de la langue courante), que la structure des sections est identique, que le contenu exécutable de chaque bloc de code est rigoureusement le même d'une langue à l'autre, que les diagrammes mermaid partagent la même suite de nœuds, que les badges pointent vers les mêmes URL, et que seule la version arabe est enveloppée dans `<div dir="rtl">`. Les commentaires peuvent être traduits, les commandes et les noms de variables non. Les mêmes vérifications tournent aussi sous `pytest` (`tests/unit/test_readme_i18n.py`) : une divergence bloque la construction.

### Contrat de types

Les signatures du dépôt de données s'écrivent contre les protocoles `Connection` / `Row` de `db/types.py`, jamais contre un type de pilote :

```python
from waimaoban.db.types import Connection, Row

async def get_admin_id(connection: Connection) -> str | None:
    cursor = await connection.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1")
    row = await cursor.fetchone()
    return None if row is None else str(row["id"])
```

L'implémentation de `db/mysql_compat.py` n'hérite pas de ces protocoles : elle les satisfait structurellement. Changer de pilote ne demande que la surface minimale `execute` / `executemany` / `executescript` / `commit` / `rollback` / `close`, sans toucher une ligne de code métier. Les pilotes eux-mêmes (aiomysql, pymysql) ne fournissent pas de stubs de types ; `pyproject.toml` assouplit donc `ignore_missing_imports` pour ces deux paquets seulement — `Any` s'arrête à la frontière du pilote et ne fuit pas dans le code métier.

## Licence

MIT — voir [LICENSE](LICENSE).
