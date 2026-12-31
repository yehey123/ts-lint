"""Inline suppression directive parsing and filtering."""

from __future__ import annotations

import re

from ts_lint.core.models import Finding

_SUPP_PREFIX = re.compile(r"(?:#|//)\s*ts-lint:\s*ignore\b", re.IGNORECASE)


_SUPP_FULL = re.compile(
    r"(?:#|//)\s*ts-lint:\s*ignore\s*\[\s*([^\]]*)\s*\]\s*--\s*(.+)$",
    re.IGNORECASE,
)


def parse_suppressions(source: str) -> tuple[dict[int, frozenset[str]], list[tuple[int, str]]]:
    """Parse inline `ts-lint: ignore[RULE1,RULE2] -- reason` directives."""
    valid: dict[int, frozenset[str]] = {}
    malformed: list[tuple[int, str]] = []
    for idx, line in enumerate(source.splitlines(), start=1):
        m = _SUPP_PREFIX.search(line)
        if m is None or "`" in line:
            continue
        full = _SUPP_FULL.search(line[m.start() :])
        if full is None:
            malformed.append((idx, "Expected `ts-lint: ignore[RULE] -- reason`"))
            continue
        rules = frozenset(r.strip().upper() for r in full.group(1).split(",") if r.strip())
        reason = full.group(2).strip()
        if not rules or not reason:
            malformed.append((idx, "Both `[RULE]` and `-- reason` must be non-empty"))
            continue
        existing = valid.get(idx, frozenset())
        valid[idx] = existing | rules
    return valid, malformed


def filter_suppressed(
    findings: list[Finding],
    suppressions: dict[int, frozenset[str]],
) -> list[Finding]:
    """Drop findings suppressed on their line."""
    return [f for f in findings if f.rule.upper() not in suppressions.get(f.line, frozenset())]
