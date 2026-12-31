from __future__ import annotations

from pathlib import Path

from ts_lint.rules import _eslint_msg_to_finding


def test_missing_or_non_int_positions_default_to_one(tmp_path: Path) -> None:
    finding = _eslint_msg_to_finding(
        {"line": None, "column": "3", "ruleId": "r", "severity": 2, "message": "m"},
        tmp_path / "a.ts",
    )
    assert (finding.line, finding.col) == (1, 1)


def test_absent_positions_default_to_one(tmp_path: Path) -> None:
    finding = _eslint_msg_to_finding({"message": "m"}, tmp_path / "a.ts")
    assert (finding.line, finding.col) == (1, 1)


def test_int_positions_are_kept(tmp_path: Path) -> None:
    finding = _eslint_msg_to_finding(
        {"line": 4, "column": 7, "ruleId": "r", "severity": 1, "message": "m"},
        tmp_path / "a.ts",
    )
    assert (finding.line, finding.col) == (4, 7)
