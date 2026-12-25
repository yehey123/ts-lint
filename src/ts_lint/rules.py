"""Static policy checks + optional eslint runner for ts-lint."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from ts_lint.core import Finding, Severity, check_artifacts, filter_suppressed, parse_suppressions

_TS_EXTS = frozenset({".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"})
_XSS_RE = re.compile(r"\bdangerouslySetInnerHTML\b|\.innerHTML\s*=")
_TS_IGNORE_RE = re.compile(r"//\s*@(?:ts-ignore|ts-nocheck)\b(.*)$")
_ESLINT_DISABLE_RE = re.compile(r"(?://|/\*)\s*eslint-disable(?:-next-line)?\b(.*)$")
_PUBLIC_SECRET_RE = re.compile(r"\bNEXT_PUBLIC_[A-Z0-9_]*(?:SECRET|PRIVATE_KEY|PASSWORD|API_KEY)\b")
_EXPLICIT_ANY_RE = re.compile(r"(?::\s*any\b|\bas\s+any\b)")
_CONSOLE_LOG_RE = re.compile(r"\bconsole\.log\s*\(")


def is_ts_file(path: Path) -> bool:
    """Return True for TypeScript/JavaScript source files."""
    return path.suffix.lower() in _TS_EXTS and not path.name.endswith(".d.ts")


def _is_test_file(path: Path) -> bool:
    posix = path.as_posix().lower()
    return (
        "/tests/" in posix
        or "/__tests__/" in posix
        or path.name.endswith((".spec.ts", ".spec.tsx", ".test.ts", ".test.tsx"))
    )


def _check_static(path: Path, source: str) -> list[Finding]:
    findings: list[Finding] = []
    is_test = _is_test_file(path)
    for idx, line in enumerate(source.splitlines(), start=1):
        if _XSS_RE.search(line):
            findings.append(
                Finding(
                    rule="TS001",
                    severity=Severity.ERROR,
                    path=path,
                    line=idx,
                    col=1,
                    message="Avoid `dangerouslySetInnerHTML`/`.innerHTML` (XSS hazard)",
                )
            )
        tm = _TS_IGNORE_RE.search(line)
        if tm and "--" not in tm.group(1):
            findings.append(
                Finding(
                    rule="TS002",
                    severity=Severity.ERROR,
                    path=path,
                    line=idx,
                    col=1,
                    message=(
                        "Use `@ts-expect-error -- reason` instead of bare "
                        "`@ts-ignore`/`@ts-nocheck`"
                    ),
                )
            )
        em = _ESLINT_DISABLE_RE.search(line)
        if em and "--" not in em.group(1):
            findings.append(
                Finding(
                    rule="TS002",
                    severity=Severity.WARNING,
                    path=path,
                    line=idx,
                    col=1,
                    message="`eslint-disable` should include `-- reason` explanation",
                )
            )
        if _PUBLIC_SECRET_RE.search(line):
            findings.append(
                Finding(
                    rule="TS003",
                    severity=Severity.ERROR,
                    path=path,
                    line=idx,
                    col=1,
                    message="`NEXT_PUBLIC_*` secret variable is bundled into browser JavaScript",
                )
            )
        if not is_test and _EXPLICIT_ANY_RE.search(line):
            findings.append(
                Finding(
                    rule="TS004",
                    severity=Severity.WARNING,
                    path=path,
                    line=idx,
                    col=1,
                    message="Avoid explicit `any` type escape; use `unknown` or a concrete type",
                )
            )
        if not is_test and _CONSOLE_LOG_RE.search(line):
            findings.append(
                Finding(
                    rule="TS005",
                    severity=Severity.WARNING,
                    path=path,
                    line=idx,
                    col=1,
                    message=(
                        "Remove `console.log()` from production code or use a structured logger"
                    ),
                )
            )
    return findings


def _find_local_eslint(path: Path) -> tuple[Path, Path] | None:
    for parent in path.parents:
        candidate = parent / "node_modules" / ".bin" / "eslint"
        if candidate.is_file():
            return candidate, parent
    exe = shutil.which("eslint")
    return (Path(exe), path.parent) if exe else None


def _run_eslint(path: Path) -> list[Finding]:
    found = _find_local_eslint(path)
    if found is None:
        return []
    exe, cwd = found
    proc = subprocess.run(
        [str(exe), "--format", "json", "--max-warnings=0", str(path)],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if not proc.stdout.strip():
        return []
    try:
        items = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return []
    out: list[Finding] = []
    for entry in items if isinstance(items, list) else []:
        for msg in entry.get("messages", []) if isinstance(entry, dict) else []:
            if not isinstance(msg, dict):
                continue
            out.append(
                Finding(
                    rule=str(msg.get("ruleId") or "eslint"),
                    severity=Severity.ERROR if msg.get("severity") == 2 else Severity.WARNING,
                    path=path,
                    line=int(msg.get("line") or 1),
                    col=int(msg.get("column") or 1),
                    message=str(msg.get("message") or ""),
                    source="eslint",
                )
            )
    return out


def check_file(path: Path, *, run_external: bool = True) -> list[Finding]:
    """Run static TS rules + optional local eslint on *path*."""
    try:
        source = path.read_text(encoding="utf-8")
    except OSError:
        return []
    supps, malformed = parse_suppressions(source)
    findings = [
        Finding(rule="SUPP001", severity=Severity.ERROR, path=path, line=ln, col=1, message=m)
        for ln, m in malformed
    ]
    findings.extend(check_artifacts(path, source, "TS006"))
    findings.extend(_check_static(path, source))
    if run_external:
        findings.extend(_run_eslint(path))
    return filter_suppressed(findings, supps)
