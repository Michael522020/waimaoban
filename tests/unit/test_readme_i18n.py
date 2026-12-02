"""README 多语言一致性：把漂移挡在测试阶段。

脚本本体在 scripts/check_readme_i18n.py（也可单独跑），这里包一层 pytest 用例，
这样 `pytest` 本身就能拦住多语言文档不一致，不依赖 CI 里额外的步骤。
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _ROOT / "scripts" / "check_readme_i18n.py"


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_readme_i18n", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_readme_i18n"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def checker() -> ModuleType:
    return _load_script()


def test_readme_i18n_consistent(checker: ModuleType) -> None:
    problems = checker.check()
    assert not problems, "README 多语言不一致：\n" + "\n".join(problems)


def test_all_languages_present(checker: ModuleType) -> None:
    for filename, label in checker.LANGUAGES:
        path = _ROOT / filename
        assert path.exists(), f"缺少 {filename}（{label}）"
        text = path.read_text(encoding="utf-8")
        assert label in text, f"{filename} 的切换条缺少「{label}」"


def test_rtl_wrapped_only_for_arabic(checker: ModuleType) -> None:
    for filename, _ in checker.LANGUAGES:
        text = (_ROOT / filename).read_text(encoding="utf-8")
        wrapped = text.lstrip().startswith('<div dir="rtl">')
        should = filename in checker.RTL_LANGUAGES
        assert wrapped == should, f"{filename} 的 RTL 包裹不符合预期"


def test_mermaid_diagrams_have_no_ampersand(checker: ModuleType) -> None:
    """mermaid 里 '&' 是多节点连接符，会让整张图解析失败。"""
    for filename, _ in checker.LANGUAGES:
        text = (_ROOT / filename).read_text(encoding="utf-8")
        diagrams = checker.MERMAID_RE.findall(text)
        assert len(diagrams) == 1, f"{filename} 应有 1 张 mermaid 图"
        assert "&" not in diagrams[0], f"{filename} 的 mermaid 图含 '&'"


def test_no_unregistered_language_file(checker: ModuleType) -> None:
    """新增语种必须登记进 LANGUAGES，否则切换条分叉查不出来。"""
    registered = {filename for filename, _ in checker.LANGUAGES}
    on_disk = {
        path.name
        for path in _ROOT.glob("README*.md")
        if path.name != "README.md" and re.fullmatch(r"README(?:\.[A-Za-z-]+)?\.md", path.name)
    }
    assert not (on_disk - registered), f"未登记的语言文件：{sorted(on_disk - registered)}"
