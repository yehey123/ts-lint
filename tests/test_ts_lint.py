"""Tests for ts-lint rules."""

from __future__ import annotations

from pathlib import Path

from ts_lint.rules import check_file


def _rules(tmp_path: Path, rel: str, code: str) -> list[str]:
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(code, encoding="utf-8")
    return [f.rule for f in check_file(p, run_external=False)]


def test_ts_security_and_hygiene_rules(tmp_path: Path) -> None:
    bad = (
        "// @ts-ignore\n"
        "const secret = process.env.NEXT_PUBLIC_API_KEY;\n"
        "export function x(v: any) { console.log(v); return { dangerouslySetInnerHTML: v }; }\n"
    )
    rules = _rules(tmp_path, "src/App.tsx", bad)
    assert {"TS001", "TS002", "TS003", "TS004", "TS005"} <= set(rules)

    good = (
        "// @ts-expect-error -- upstream typedef missing prop\n"
        "export function x(v: unknown): string { return String(v); }\n"
    )
    assert _rules(tmp_path, "src/Clean.ts", good) == []
