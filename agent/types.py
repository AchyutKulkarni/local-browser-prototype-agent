from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

REQUIRED_FILES = ("index.html", "styles.css", "script.js")


@dataclass
class GeneratedPrototype:
    files: dict[str, str] = field(default_factory=dict)
    summary: str = ""


@dataclass
class AgentStep:
    index: int
    action: str
    rationale: str
    observation: str
    validation_issues: list[str]


@dataclass
class AgentRunResult:
    success: bool
    committed: bool
    prompt: str
    output_dir: Path
    files: dict[str, str]
    steps: list[AgentStep]
    validation_issues: list[str]
