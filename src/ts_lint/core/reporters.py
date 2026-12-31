"""Text and GitHub annotation reporters."""

from __future__ import annotations

from pathlib import Path

from ts_lint.core.models import Finding, Severity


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
