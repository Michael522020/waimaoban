"""README 多语言一致性校验。

用法：
    python scripts/check_readme_i18n.py

仓库根目录下的 README*.md 是同一份文档的多个语言版本，靠顶部「语言切换条」
互相跳转。这份脚本把容易漂移的几项固化成可执行的检查：

1. **切换条互链完整**：每份文件都要链到其余全部语言，且当前语言用粗体标出、
   粗体恰好一个；链接目标必须真实存在。
2. **章节结构一致**：标题数量、层级序列一致（标题文字本身因语言而异，不做校验）。
3. **可执行代码逐字相同**：代码块里的命令行、变量名、环境变量名必须完全一致，
   注释允许本地化。这是防漂移的关键——某个语言版本里手滑改了命令名，
   只有这一项能抓到。
4. **mermaid 图结构一致**：节点 id 序列必须一致（标签文字允许翻译），
   且图内不得出现 `&`（mermaid 里它是多节点连接符，会让整图解析失败）。
5. **徽章链接一致**：CI / License 两个徽章的地址不能各语言分叉。
6. **书写方向**：仅阿拉伯语版本用 `<div dir="rtl">` 包裹。

退出码 0 表示全部通过，1 表示有问题（会逐条打印）。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 语言清单：文件名 → 切换条上显示的名字。顺序即切换条的排列顺序。
LANGUAGES: list[tuple[str, str]] = [
    ("README.md", "English"),
    ("README.zh-CN.md", "简体中文"),
    ("README.zh-TW.md", "繁體中文"),
    ("README.ja.md", "日本語"),
    ("README.ko.md", "한국어"),
    ("README.de.md", "Deutsch"),
    ("README.fr.md", "Français"),
    ("README.es.md", "Español"),
    ("README.pt-BR.md", "Português"),
    ("README.ar.md", "العربية"),
]

RTL_LANGUAGES = {"README.ar.md"}

SWITCHER_RE = re.compile(r"\]\((README[^)]*)\)")
BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
HEADING_RE = re.compile(r"^(#{2,3}) (.+)$", re.MULTILINE)
CODE_BLOCK_RE = re.compile(r"```(bash|python)\n(.*?)```", re.DOTALL)
MERMAID_RE = re.compile(r"```mermaid\n(.*?)```", re.DOTALL)
NODE_ID_RE = re.compile(r"^\s*(\w+)\[", re.MULTILINE)
# 密码占位符各语言写法不同（your-password / 你的密码 / 你的密碼），归一化后再比对
PASSWORD_RE = re.compile(r"(PASSWORD=)\S+")


def strip_comments(code: str) -> str:
    """去掉整行注释与行尾注释，只留可执行内容。

    行尾注释要求 `#` 前至少有一个空格，避免误伤 URL 里的 `#`。
    """
    lines = []
    for raw in code.split("\n"):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        line = re.sub(r"\s+#.*$", "", line).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def normalize_code(code: str) -> str:
    """归一化代码块：去注释 + 归一化密码占位符。"""
    return PASSWORD_RE.sub(r"\1<placeholder>", strip_comments(code))


def extract_switcher(text: str) -> str | None:
    """取顶部语言切换条那一行。"""
    for line in text.split("\n")[:10]:
        if "README" in line and "·" in line:
            return line
    return None


def check() -> list[str]:
    problems: list[str] = []

    # --- 0. 文件都存在 ---
    contents: dict[str, str] = {}
    for filename, _ in LANGUAGES:
        path = ROOT / filename
        if not path.exists():
            problems.append(f"{filename}: 文件不存在")
            continue
        contents[filename] = path.read_text(encoding="utf-8")
    if problems:
        return problems

    filenames = [name for name, _ in LANGUAGES]
    labels = dict(LANGUAGES)

    # --- 0b. 根目录里有没有未登记的 README 语言文件 ---
    # 新增语种时如果只建了文件、忘了在 LANGUAGES 里登记（或忘了更新切换条），
    # 上面的互链检查看不见它。这里扫一遍根目录，把漏登记的揪出来。
    on_disk = {
        path.name
        for path in ROOT.glob("README*.md")
        if path.name != "README.md"
        and re.fullmatch(r"README(?:\.[A-Za-z-]+)?\.md", path.name)
    }
    registered = set(filenames)
    for unregistered in sorted(on_disk - registered):
        problems.append(
            f"{unregistered}: 根目录存在未登记的语言文件，"
            "请把它加进 LANGUAGES 清单并更新各语言切换条"
        )

    # --- 1. 切换条 ---
    for filename in filenames:
        text = contents[filename]
        switcher = extract_switcher(text)
        if switcher is None:
            problems.append(f"{filename}: 找不到顶部语言切换条")
            continue

        linked = set(SWITCHER_RE.findall(switcher))
        expected = set(filenames) - {filename}
        for missing in sorted(expected - linked):
            problems.append(f"{filename}: 切换条缺少链接 {missing}")
        for extra in sorted(linked - expected):
            problems.append(f"{filename}: 切换条出现多余链接 {extra}")
        for target in sorted(linked):
            if not (ROOT / target).exists():
                problems.append(f"{filename}: 切换条死链 {target}")

        bolds = BOLD_RE.findall(switcher)
        if len(bolds) != 1:
            problems.append(f"{filename}: 切换条粗体标记应为 1 个，实际 {len(bolds)} 个 {bolds}")
        elif bolds[0] != labels[filename]:
            problems.append(
                f"{filename}: 切换条加粗的是「{bolds[0]}」，应为「{labels[filename]}」"
            )

    # --- 2. 章节结构 ---
    heading_shapes = {
        name: [(len(marker), title) for marker, title in HEADING_RE.findall(contents[name])]
        for name in filenames
    }
    levels = {name: [level for level, _ in shape] for name, shape in heading_shapes.items()}
    reference = levels[filenames[0]]
    for name in filenames[1:]:
        if levels[name] != reference:
            problems.append(f"{name}: 章节层级与 {filenames[0]} 不一致")
    if reference and not all(len(shape) == len(reference) for shape in heading_shapes.values()):
        problems.append("各语言章节数量不一致")

    # --- 3. 代码块内容 ---
    code_blocks = {
        name: [
            (lang, normalize_code(body))
            for lang, body in CODE_BLOCK_RE.findall(contents[name])
        ]
        for name in filenames
    }
    reference_blocks = code_blocks[filenames[0]]
    reference_name = filenames[0]
    for name in filenames[1:]:
        blocks = code_blocks[name]
        if len(blocks) != len(reference_blocks):
            problems.append(
                f"{name}: 代码块数量 {len(blocks)}，与 {reference_name} 的 "
                f"{len(reference_blocks)} 不一致"
            )
            continue
        for index, ((lang_a, body_a), (lang_b, body_b)) in enumerate(
            zip(reference_blocks, blocks, strict=True)
        ):
            if lang_a != lang_b:
                problems.append(f"{name}: 第 {index + 1} 个代码块语言标记 {lang_b}，应为 {lang_a}")
            if body_a != body_b:
                problems.append(
                    f"{name}: 第 {index + 1} 个代码块的可执行内容与 {reference_name} 不一致"
                )

    # --- 4. mermaid 结构 ---
    mermaid_blocks = {
        name: MERMAID_RE.findall(contents[name]) for name in filenames
    }
    for name in filenames:
        if len(mermaid_blocks[name]) != 1:
            problems.append(f"{name}: 应有 1 张 mermaid 图，实际 {len(mermaid_blocks[name])} 张")
            continue
        diagram = mermaid_blocks[name][0]
        if "&" in diagram:
            problems.append(f"{name}: mermaid 图内含 '&'，会破坏解析")
    if all(len(mermaid_blocks[name]) == 1 for name in filenames):
        reference_nodes = NODE_ID_RE.findall(mermaid_blocks[filenames[0]][0])
        for name in filenames[1:]:
            nodes = NODE_ID_RE.findall(mermaid_blocks[name][0])
            if nodes != reference_nodes:
                problems.append(f"{name}: mermaid 节点序列与 {filenames[0]} 不一致")

    # --- 5. 徽章 ---
    badge_re = re.compile(r"https://[^\s)\"]*?(?:actions|badge)[^\s)\"]*")
    reference_badges = sorted(set(badge_re.findall(contents[filenames[0]])))
    for name in filenames[1:]:
        badges = sorted(set(badge_re.findall(contents[name])))
        if badges != reference_badges:
            problems.append(f"{name}: 徽章地址与 {filenames[0]} 不一致")

    # --- 6. 书写方向 ---
    for name in filenames:
        wrapped = contents[name].lstrip().startswith('<div dir="rtl">')
        should = name in RTL_LANGUAGES
        if wrapped != should:
            problems.append(
                f"{name}: RTL 包裹应为 {'有' if should else '无'}，实际 {'有' if wrapped else '无'}"
            )

    return problems


def main() -> int:
    problems = check()
    if problems:
        print(f"README 多语言一致性校验：{len(problems)} 处问题")
        for item in problems:
            print(f"  - {item}")
        return 1
    print(f"README 多语言一致性校验通过（{len(LANGUAGES)} 个语言版本）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
