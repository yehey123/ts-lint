from __future__ import annotations

import json
from pathlib import Path

from ts_lint.core import Finding, Severity, hook_result


def _findings(path: Path) -> list[Finding]:
    return [
        Finding(rule="TEST001", severity=Severity.ERROR, path=path, line=1, col=1, message="bad")
    ]


def _clean(path: Path) -> list[Finding]:
    return []


def _matcher(path: Path) -> bool:
    return path.suffix == ".txt"


def _sample(tmp_path: Path) -> Path:
    path = tmp_path / "sample.txt"
    path.write_text("x\n", encoding="utf-8")
    return path


def _claude_payload(path: Path) -> str:
    return json.dumps({"tool_input": {"file_path": str(path)}})


def _agy_payload(path: Path) -> str:
    return json.dumps({"toolCall": {"args": {"path": str(path)}}})


def test_claude_findings_block(tmp_path: Path) -> None:
    result = hook_result(
        _claude_payload(_sample(tmp_path)),
        _findings,
        target="claude",
        strict=False,
        matcher=_matcher,
    )
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "TEST001" in result.stderr
    assert "fix before continuing" in result.stderr


def test_claude_clean_passes(tmp_path: Path) -> None:
    result = hook_result(
        _claude_payload(_sample(tmp_path)), _clean, target="claude", strict=False, matcher=_matcher
    )
    assert (result.exit_code, result.stdout, result.stderr) == (0, "", "")


def test_claude_missing_file_passes(tmp_path: Path) -> None:
    missing = tmp_path / "missing.txt"
    result = hook_result(
        _claude_payload(missing), _findings, target="claude", strict=False, matcher=_matcher
    )
    assert (result.exit_code, result.stdout, result.stderr) == (0, "", "")


def test_claude_invalid_json_exits_two(tmp_path: Path) -> None:
    result = hook_result("{not json", _findings, target="claude", strict=False, matcher=_matcher)
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "invalid JSON" in result.stderr


def test_empty_stdin_passes(tmp_path: Path) -> None:
    result = hook_result("  \n", _findings, target="claude", strict=False, matcher=_matcher)
    assert (result.exit_code, result.stdout, result.stderr) == (0, "", "")


def test_agy_findings_overwrite_result(tmp_path: Path) -> None:
    result = hook_result(
        _agy_payload(_sample(tmp_path)), _findings, target="agy", strict=False, matcher=_matcher
    )
    assert result.exit_code == 0
    assert result.stderr == ""
    assert "TEST001" in json.loads(result.stdout)["overwriteResult"]


def test_agy_clean_prints_empty_object(tmp_path: Path) -> None:
    result = hook_result(
        _agy_payload(_sample(tmp_path)), _clean, target="agy", strict=False, matcher=_matcher
    )
    assert (result.exit_code, result.stdout, result.stderr) == (0, "{}", "")


def test_agy_missing_file_prints_empty_object(tmp_path: Path) -> None:
    result = hook_result(
        _agy_payload(tmp_path / "missing.txt"),
        _findings,
        target="agy",
        strict=False,
        matcher=_matcher,
    )
    assert (result.exit_code, result.stdout, result.stderr) == (0, "{}", "")


def test_agy_error_payload_prints_empty_object(tmp_path: Path) -> None:
    payload = json.dumps(
        {"toolCall": {"args": {"path": str(_sample(tmp_path))}}, "error": "tool failed"}
    )
    result = hook_result(payload, _findings, target="agy", strict=False, matcher=_matcher)
    assert (result.exit_code, result.stdout, result.stderr) == (0, "{}", "")


def test_agy_invalid_json_exits_two() -> None:
    result = hook_result("{not json", _findings, target="agy", strict=False, matcher=_matcher)
    assert result.exit_code == 2
    assert "invalid JSON" in result.stderr
