"""Finding and Severity models for lint findings."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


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
