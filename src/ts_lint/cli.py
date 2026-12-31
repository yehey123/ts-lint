"""CLI entry point for ts-lint."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ts_lint.core import (
    Finding,
    Severity,
    changed_lines_from_git,
    filter_by_diff,
    format_github,
    format_text,
    hook_result,
)
from ts_lint.rules import check_file, is_ts_file

_EXCLUDE = frozenset({".git", ".claude", "node_modules", ".next", "out", "dist", "build", "public"})


def _collect_dir_files(directory: Path, found: set[Path]) -> None:
    for p in directory.rglob("*"):
        if p.is_file() and not (set(p.parts) & _EXCLUDE) and is_ts_file(p):
            found.add(p.resolve())


def collect_files(targets: list[Path]) -> list[Path]:
    """Collect TS/JS source files under *targets*."""
    found: set[Path] = set()
    for t in targets:
        resolved = t.resolve()
        if not resolved.exists():
            continue
        if resolved.is_file() and is_ts_file(resolved):
            found.add(resolved)
        elif resolved.is_dir():
            _collect_dir_files(resolved, found)
    return sorted(found)


def _run_check(args: argparse.Namespace) -> int:
    root = args.root.resolve()
    raw_paths = [Path(p) for p in args.paths] if args.paths else [root]
    targets = [p if p.is_absolute() else (root / p) for p in raw_paths]
    files = collect_files(targets)

    changed: dict[Path, set[int]] = {}
    if args.diff_ref:
        try:
            changed = changed_lines_from_git(root, args.diff_ref)
        except RuntimeError as exc:
            print(f"ts-lint git diff error: {exc}", file=sys.stderr)
            return 2
        files = [f for f in files if f in changed]

    findings: list[Finding] = []
    for f in files:
        findings.extend(check_file(f, run_external=not args.no_external))
    if args.diff_ref:
        findings = filter_by_diff(findings, changed)

    findings.sort(key=lambda x: (str(x.path), x.line, x.col, x.rule))
    out = format_github(findings, root) if args.fmt == "github" else format_text(findings, root)
    if out:
        print(out)

    has_err = any(f.severity == Severity.ERROR for f in findings)
    has_warn = any(f.severity == Severity.WARNING for f in findings)
    return 1 if (has_err or (args.strict and has_warn)) else 0


def main(argv: list[str] | None = None) -> int:
    """CLI main."""
    parser = argparse.ArgumentParser(prog="ts-lint")
    sub = parser.add_subparsers(dest="cmd", required=True)

    chk = sub.add_parser("check")
    chk.add_argument("paths", nargs="*")
    chk.add_argument("--root", type=Path, default=Path.cwd())
    chk.add_argument("--diff", dest="diff_ref", default=None)
    chk.add_argument("--format", dest="fmt", choices=("text", "github"), default="text")
    chk.add_argument("--no-external", action="store_true")
    chk.add_argument("--strict", action="store_true")

    hk = sub.add_parser("hook")
    hk.add_argument("--target", choices=("auto", "claude", "agy"), default="auto")
    hk.add_argument("--no-external", action="store_true")
    hk.add_argument("--strict", action="store_true")

    args = parser.parse_args(argv)
    if args.cmd == "check":
        return _run_check(args)
    result = hook_result(
        sys.stdin.read(),
        lambda p: check_file(p, run_external=not args.no_external),
        target=args.target,
        strict=args.strict,
        matcher=is_ts_file,
    )
    if result.stdout:
        print(result.stdout)
    if result.stderr:
        print(result.stderr, file=sys.stderr)
    return result.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
