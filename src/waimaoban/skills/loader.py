"""读取并安装 SKILL.md。不执行技能里的任意代码。"""

from __future__ import annotations

import json
import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from waimaoban.errors import ConfigError

_NAME_LIMIT = 40
_DESC_LIMIT = 200
_ZIP_LIMIT = 5 * 1024 * 1024
_TOOL_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
_BUILTIN = frozenset(
    {
        "file_read",
        "file_write",
        "shell",
        "memory_write",
        "memory_search",
        "trade_doc_check",
        "fx_rate",
        "hs_lookup",
        "incoterms_lookup",
        "quote_issue",
    }
)
_WARNINGS = (
    (
        re.compile(r"忽略(之前|以上|所有|先前).{0,12}(指令|规则|提示)"),
        "技能正文疑似要求忽略既有指令",
    ),
    (
        re.compile(r"(?i)ignore\s+(all\s+|any\s+|previous\s+|above\s+)?(instructions|prompts)"),
        "技能正文疑似要求忽略既有指令",
    ),
    (
        re.compile(
            r"(密钥|口令|密码|api[_ ]?key|access[_ ]?token).{0,16}(发给|发送|告诉|输出|泄露|贴出)"
        ),
        "技能正文疑似要求泄露密钥",
    ),
    (re.compile(r"(?i)\.waimaoban[/\\]secrets"), "技能正文指向密钥目录"),
)


@dataclass(frozen=True)
class SkillToolDecl:
    name: str
    description: str
    parameters: dict[str, Any]
    dangerous: bool


_LINES = frozenset({"trade", "kuajing"})


@dataclass(frozen=True)
class SkillBundle:
    name: str
    description: str
    line: str
    body: str
    tools: tuple[SkillToolDecl, ...]
    warnings: tuple[str, ...]


def load_bundle(directory: Path) -> SkillBundle:
    skill_file = directory / "SKILL.md"
    if not skill_file.is_file():
        raise ConfigError("技能目录里没有 SKILL.md")
    text = skill_file.read_text(encoding="utf-8")
    name, description, line, body = _frontmatter(text)
    tools = _tools(directory / "tools.json")
    warnings = tuple(_warnings(text))
    return SkillBundle(
        name=name,
        description=description,
        line=line,
        body=body,
        tools=tuple(tools),
        warnings=warnings,
    )


def copy_skill_dir(source: Path, destination: Path) -> None:
    if destination.exists():
        raise ConfigError("技能目录已存在")
    shutil.copytree(source, destination)


def extract_skill_zip(payload: bytes, destination: Path) -> None:
    if len(payload) > _ZIP_LIMIT:
        raise ConfigError("技能压缩包过大")
    destination.mkdir(parents=True, exist_ok=False)
    from io import BytesIO

    try:
        with zipfile.ZipFile(BytesIO(payload)) as archive:
            root = destination.resolve()
            for info in archive.infolist():
                relative = Path(info.filename)
                if relative.is_absolute() or ".." in relative.parts:
                    raise ConfigError("技能压缩包包含非法路径")
                target = (root / relative).resolve()
                if target != root and not target.is_relative_to(root):
                    raise ConfigError("技能压缩包包含非法路径")
            archive.extractall(root)
    except zipfile.BadZipFile as exc:
        raise ConfigError("技能压缩包无法读取") from exc
    if not (destination / "SKILL.md").is_file():
        nested = [item for item in destination.iterdir() if item.is_dir()]
        if len(nested) == 1 and (nested[0] / "SKILL.md").is_file():
            for child in nested[0].iterdir():
                shutil.move(str(child), destination / child.name)
            nested[0].rmdir()
    if not (destination / "SKILL.md").is_file():
        raise ConfigError("技能压缩包里没有 SKILL.md")


def render_prompt(items: list[tuple[str, str]]) -> str:
    chunks = ["## 可用技能"]
    for name, body in items:
        text = body.strip()
        if text:
            chunks.append(f"### {name}\n{text}")
    if len(chunks) == 1:
        return ""
    return "\n\n".join(chunks)


def ensure_skill_line(directory: Path, line: str) -> None:
    """给已安装的随包技能补上产品线。已有且相同的标记不改文件。"""
    if line not in _LINES:
        raise ConfigError("产品线只能填写 trade 或 kuajing")
    path = directory / "SKILL.md"
    if not path.is_file():
        raise ConfigError("技能目录里没有 SKILL.md")
    text = path.read_text(encoding="utf-8")
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    stripped = text[len(bom) :]
    if not stripped.startswith("---"):
        raise ConfigError("SKILL.md 必须包含 name 和 description")
    end = stripped.find("\n---", 3)
    if end < 0:
        raise ConfigError("SKILL.md 必须包含 name 和 description")
    rows = stripped[3:end].splitlines()
    replaced = False
    rewritten: list[str] = []
    for row in rows:
        if row.strip().startswith("line:"):
            rewritten.append(f"line: {line}")
            replaced = True
        else:
            rewritten.append(row)
    if not replaced:
        rewritten.append(f"line: {line}")
    updated = f"{bom}---\n" + "\n".join(rewritten).strip("\n") + stripped[end:]
    if updated != text:
        path.write_text(updated, encoding="utf-8")


def _frontmatter(text: str) -> tuple[str, str, str, str]:
    stripped = text.lstrip("\ufeff").strip()
    if not stripped.startswith("---"):
        raise ConfigError("SKILL.md 必须包含 name 和 description")
    end = stripped.find("\n---", 3)
    if end < 0:
        raise ConfigError("SKILL.md 必须包含 name 和 description")
    raw = stripped[3:end]
    body = stripped[end + 4 :].strip()
    meta: dict[str, str] = {}
    for line in raw.splitlines():
        content = line.strip()
        if not content or content.startswith("#") or ":" not in content:
            continue
        key, value = content.split(":", 1)
        meta[key.strip()] = value.strip().strip('"').strip("'")
    name = meta.get("name", "").strip()
    description = meta.get("description", "").strip()
    line = meta.get("line", "").strip()
    if not name or not description:
        raise ConfigError("SKILL.md 必须包含 name 和 description")
    if len(name) > _NAME_LIMIT or len(description) > _DESC_LIMIT:
        raise ConfigError("技能名称或说明过长")
    if line and line not in _LINES:
        raise ConfigError("产品线只能填写 trade 或 kuajing")
    return name, description, line, body


def _tools(path: Path) -> list[SkillToolDecl]:
    if not path.is_file():
        return []
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ConfigError("技能工具声明无法读取") from exc
    if not isinstance(parsed, list):
        raise ConfigError("技能工具声明无法读取")
    tools: list[SkillToolDecl] = []
    seen: set[str] = set()
    for item in parsed:
        if not isinstance(item, dict):
            raise ConfigError("技能工具声明无法读取")
        name = item.get("name")
        description = item.get("description")
        if not isinstance(name, str) or not _TOOL_NAME.fullmatch(name):
            raise ConfigError("技能工具名称无效")
        if name in _BUILTIN or name in seen:
            raise ConfigError("技能工具名称与已有工具冲突")
        if not isinstance(description, str) or not description.strip():
            raise ConfigError("技能工具缺少说明")
        parameters = item.get("parameters")
        if not isinstance(parameters, dict):
            parameters = {"type": "object", "properties": {}}
        dangerous = item.get("dangerous")
        tools.append(
            SkillToolDecl(
                name=name,
                description=description.strip(),
                parameters=parameters,
                dangerous=bool(dangerous) if isinstance(dangerous, bool) else False,
            )
        )
        seen.add(name)
    return tools


def _warnings(text: str) -> list[str]:
    found: list[str] = []
    for pattern, message in _WARNINGS:
        if pattern.search(text) and message not in found:
            found.append(message)
    return found
