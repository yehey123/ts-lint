"""Claude Code and Antigravity PostToolUse hook IO."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ts_lint.core.models import Finding, Severity
from ts_lint.core.reporters import rel_path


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


@dataclass(frozen=True)
class HookResult:
    """Exit code plus the text the hook caller must print."""

    exit_code: int
    stdout: str = ""
    stderr: str = ""


def hook_result(
    raw: str,
    check_single: Callable[[Path], list[Finding]],
    *,
    target: str,
    strict: bool,
    matcher: Callable[[Path], bool],
) -> HookResult:
    """Compute the Claude Code and Antigravity (agy) PostToolUse reply for one payload."""
    text = raw.strip()
    if not text:
        return HookResult(0)
    try:
        payload: dict[str, Any] = json.loads(text)
    except json.JSONDecodeError as exc:
        return HookResult(2, stderr=f"ts-lint hook invalid JSON: {exc}")
    resolved_target = ("agy" if "toolCall" in payload else "claude") if target == "auto" else target
    if resolved_target == "agy" and payload.get("error"):
        return HookResult(0, stdout="{}")
    file_path = _extract_hook_path(payload, resolved_target)
    if file_path is None or not file_path.is_file() or not matcher(file_path):
        return HookResult(0, stdout="{}" if resolved_target == "agy" else "")
    lines = _blocking_lines(check_single(file_path.resolve()), file_path.parent, strict=strict)
    if not lines:
        return HookResult(0, stdout="{}" if resolved_target == "agy" else "")
    msg = "ts-lint violations (fix before continuing):\n" + "\n".join(lines)
    if resolved_target == "agy":
        return HookResult(0, stdout=json.dumps({"overwriteResult": msg}))
    return HookResult(2, stderr=msg)
