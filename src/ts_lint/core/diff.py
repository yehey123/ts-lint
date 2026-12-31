"""Git diff parsing and filtering of findings to changed lines."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from ts_lint.core.models import Finding

_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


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
