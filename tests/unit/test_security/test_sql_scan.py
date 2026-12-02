"""扫描源码里不该出现的明文日志和拼接 SQL。"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "src" / "waimaoban"
_LOG = re.compile(
    r"logger\.(debug|info|warning|error|exception)\([^)]*(api_key|password|token|secret)"
)
_SQL = re.compile(r"""\.execute\(\s*f[\"']|\.executescript\(\s*f[\"']""")


def test_logs_and_sql_stay_parameterized() -> None:
    offenders: list[str] = []
    for path in ROOT.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if _LOG.search(text) or _SQL.search(text):
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []
