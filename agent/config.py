from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AgentConfig:
    ollama_url: str
    model: str
    fallback_model: str | None
    timeout_seconds: int
    workspace_dir: Path
    preview_port: int


def load_config(
    model_override: str | None = None,
    port_override: int | None = None,
    workspace_override: str | None = None,
) -> AgentConfig:
    workspace_dir = Path(
        workspace_override
        or os.getenv("CODEACT_WORKSPACE_DIR")
        or "workspace"
    ).expanduser()

    return AgentConfig(
        ollama_url=os.getenv("OLLAMA_URL", "http://127.0.0.1:11434/api/generate"),
        model=model_override or os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b"),
        fallback_model=os.getenv("OLLAMA_FALLBACK_MODEL") or None,
        timeout_seconds=int(os.getenv("OLLAMA_TIMEOUT_SECONDS", "180")),
        workspace_dir=workspace_dir,
        preview_port=port_override or int(os.getenv("CODEACT_PREVIEW_PORT", "8000")),
    )
