"""Shared finding model, suppressions, reporters, diff filter, and hook IO for ts-lint."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

_SUPP_PREFIX = re.compile(r"(?:#|//)\s*ts-lint:\s*ignore\b", re.IGNORECASE)
_SUPP_FULL = re.compile(
    r"(?:#|//)\s*ts-lint:\s*ignore\s*\[\s*([^\]]*)\s*\]\s*--\s*(.+)$",
    re.IGNORECASE,
)
_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
_ARTIFACT_RE = re.compile(
    r"^<{7}( |$)|^>{7}( |$)|<{4,} *SEARCH|-{4,} *SEARCH|\+{3,} *REPLACE|>{4,}\+{2,}"
)


class Severity(StrEnum):
    """Severity level for ts-lint findings."""

    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class Finding:
    """A single lint finding."""

    rule: str
    severity: Severity
    path: Path
    line: int
    col: int
    message: str
    source: str = "ts-lint"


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


def filter_suppressed(
    findings: list[Finding],
    suppressions: dict[int, frozenset[str]],
) -> list[Finding]:
    """Drop findings suppressed on their line."""
    return [f for f in findings if f.rule.upper() not in suppressions.get(f.line, frozenset())]


def _run_git_diff(repo_root: Path, base_ref: str) -> str:
    for ref in (f"{base_ref}...HEAD", base_ref):
        proc = subprocess.run(
            ["git", "diff", "--unified=0", "--no-color", ref],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            return proc.stdout
    raise RuntimeError(proc.stderr.strip() or f"git diff failed for {base_ref}")


def changed_lines_from_git(repo_root: Path, base_ref: str) -> dict[Path, set[int]]:
    """Return mapping of resolved changed files to added line numbers."""
    stdout = _run_git_diff(repo_root, base_ref)
    result: dict[Path, set[int]] = {}
    current: Path | None = None
    for line in stdout.splitlines():
        if line.startswith("+++ b/"):
            current = (repo_root / line[6:]).resolve()
            result.setdefault(current, set())
        elif line.startswith("+++ /dev/null"):
            current = None
        elif current is not None and line.startswith("@@ "):
            hm = _HUNK_RE.match(line)
            if hm:
                start = int(hm.group(1))
                count = int(hm.group(2)) if hm.group(2) is not None else 1
                result[current].update(range(start, start + count))
    return result


def filter_by_diff(findings: list[Finding], changed: dict[Path, set[int]]) -> list[Finding]:
    """Keep findings whose line is inside a changed diff hunk (or file-level line <= 1)."""
    out: list[Finding] = []
    for f in findings:
        resolved = f.path.resolve()
        if resolved not in changed:
            continue
        lines = changed[resolved]
        if f.line <= 1 or f.line in lines:
            out.append(f)
    return out


def rel_path(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def format_text(findings: list[Finding], root: Path) -> str:
    lines = [
        f"{rel_path(f.path, root)}:{f.line}:{f.col} "
        f"[{'ERROR' if f.severity == Severity.ERROR else 'WARN'}] {f.rule} {f.message}"
        for f in findings
    ]
    n_err = sum(1 for f in findings if f.severity == Severity.ERROR)
    n_warn = sum(1 for f in findings if f.severity == Severity.WARNING)
    lines.append(f"ts-lint: {n_err} errors, {n_warn} warnings")
    return "\n".join(lines)


def format_github(findings: list[Finding], root: Path) -> str:
    rows: list[str] = []
    for f in findings:
        lvl = "error" if f.severity == Severity.ERROR else "warning"
        msg = f.message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        rows.append(
            f"::{lvl} file={rel_path(f.path, root)},line={f.line},col={f.col},title={f.rule}::{msg}"
        )
    return "\n".join(rows)


def _blocking_lines(
    findings: list[Finding],
    root: Path,
    *,
    strict: bool,
    max_lines: int = 30,
) -> list[str]:
    blocking = findings if strict else [f for f in findings if f.severity == Severity.ERROR]
    if not blocking:
        return []
    lines = [
        f"{rel_path(f.path, root)}:{f.line}:{f.col} "
        f"[{'ERROR' if f.severity == Severity.ERROR else 'WARN'}] {f.rule} {f.message}"
        for f in blocking
    ]
    if len(lines) > max_lines:
        return [*lines[:max_lines], f"... ({len(lines) - max_lines} more lines truncated)"]
    return lines


def _extract_hook_path(payload: dict[str, Any], resolved_target: str) -> Path | None:
    if resolved_target == "agy":
        tool_args = payload.get("toolCall", {}).get("args", {})
        raw_path = (
            str(tool_args.get("Path") or tool_args.get("path") or tool_args.get("file_path") or "")
            if isinstance(tool_args, dict)
            else ""
        )
    else:
        tool_input = payload.get("tool_input", {})
        raw_path = str(tool_input.get("file_path", "")) if isinstance(tool_input, dict) else ""
    return Path(raw_path) if raw_path else None


def run_hook_io(
    check_single: Any,
    *,
    target: str,
    strict: bool,
    matcher: Any,
) -> int:
    """Handle Claude Code and Antigravity (agy) PostToolUse stdin/stdout/exit protocol."""
    raw = sys.stdin.read().strip()
    if not raw:
        return 0
    try:
        payload: dict[str, Any] = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(f"ts-lint hook invalid JSON: {exc}", file=sys.stderr)
        return 2

    resolved_target = ("agy" if "toolCall" in payload else "claude") if target == "auto" else target
    if resolved_target == "agy" and payload.get("error"):
        print("{}")
        return 0

    file_path = _extract_hook_path(payload, resolved_target)
    if file_path is None or not file_path.is_file() or not matcher(file_path):
        if resolved_target == "agy":
            print("{}")
        return 0

    lines = _blocking_lines(check_single(file_path.resolve()), file_path.parent, strict=strict)
    if not lines:
        if resolved_target == "agy":
            print("{}")
        return 0

    msg = "ts-lint violations (fix before continuing):\n" + "\n".join(lines)
    if resolved_target == "agy":
        print(json.dumps({"overwriteResult": msg}))
        return 0
    print(msg, file=sys.stderr)
    return 2
