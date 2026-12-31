"""Leftover merge and AI edit marker detection."""

from __future__ import annotations

import re
from pathlib import Path

from ts_lint.core.models import Finding, Severity

_ARTIFACT_RE = re.compile(
    r"^<{7}( |$)|^>{7}( |$)|<{4,} *SEARCH|-{4,} *SEARCH|\+{3,} *REPLACE|>{4,}\+{2,}"
)


def check_artifacts(path: Path, source: str, rule_id: str) -> list[Finding]:
    """Flag leftover merge/AI edit markers."""
    return [
        Finding(
            rule=rule_id,
            severity=Severity.ERROR,
            path=path,
            line=idx,
            col=1,
            message="Leftover merge or AI edit marker detected",
        )
        for idx, line in enumerate(source.splitlines(), start=1)
        if "`" not in line and _ARTIFACT_RE.search(line)
    ]
