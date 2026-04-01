from __future__ import annotations

import json
import re
from dataclasses import dataclass

from .config import AgentConfig
from .ollama import OllamaClient
from .prompts import (
    CRITIQUE_SYSTEM_PROMPT,
    SYSTEM_PROMPT,
    build_critique_prompt,
    build_generation_prompt,
    build_repair_prompt,
)
from .tools import validate_workspace, write_workspace_files
from .types import AgentRunResult, AgentStep, GeneratedPrototype, REQUIRED_FILES


class AgentProtocolError(RuntimeError):
    """Raised when the model response does not contain the expected file payload."""


@dataclass
class CritiqueResult:
    passed: bool
    issues: list[str]
    summary: str


def extract_json_object(raw_text: str) -> dict:
    text = raw_text.strip()
    first_brace = text.find("{")
    if first_brace == -1:
        raise AgentProtocolError("Model response did not contain a JSON object.")

    depth = 0
    in_string = False
    escaping = False

    for index in range(first_brace, len(text)):
        char = text[index]

        if escaping:
            escaping = False
            continue

        if char == "\\" and in_string:
            escaping = True
            continue

        if char == '"':
            in_string = not in_string
            continue

        if in_string:
            continue

        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return json.loads(text[first_brace : index + 1])

    raise AgentProtocolError("Could not parse a complete JSON object from the model response.")


def extract_json_string_value(raw_text: str, key: str) -> str | None:
    match = re.search(rf'"{re.escape(key)}"\s*:\s*"', raw_text)
    if not match:
        return None

    index = match.end()
    value_chars: list[str] = []
    escaping = False

    while index < len(raw_text):
        char = raw_text[index]

        if escaping:
            value_chars.append(char)
            escaping = False
            index += 1
            continue

        if char == "\\":
            value_chars.append(char)
            escaping = True
            index += 1
            continue

        if char == '"':
            try:
                return json.loads(f'"{"".join(value_chars)}"')
            except json.JSONDecodeError:
                return "".join(value_chars)

        value_chars.append(char)
        index += 1

    return None


def parse_generated_prototype(raw_text: str) -> GeneratedPrototype:
    try:
        payload = extract_json_object(raw_text)
        files_payload = payload.get("files") or {}
        if not isinstance(files_payload, dict):
            raise AgentProtocolError("The `files` field must be a JSON object.")

        files = {
            str(name): str(content)
            for name, content in files_payload.items()
            if str(name) in REQUIRED_FILES
        }
        summary = str(payload.get("summary", "")).strip()
    except AgentProtocolError:
        files = {
            name: value
            for name in REQUIRED_FILES
            if (value := extract_json_string_value(raw_text, name)) is not None
        }
        summary = extract_json_string_value(raw_text, "summary") or ""

    missing = [name for name in REQUIRED_FILES if name not in files]
    if missing:
        raise AgentProtocolError(
            f"Model response is missing required files: {', '.join(missing)}."
        )

    return GeneratedPrototype(files=files, summary=summary)


def parse_critique_result(raw_text: str) -> CritiqueResult:
    payload = extract_json_object(raw_text)
    issues_payload = payload.get("issues") or []
    if not isinstance(issues_payload, list):
        issues_payload = [str(issues_payload)]

    return CritiqueResult(
        passed=bool(payload.get("pass")),
        issues=[str(issue).strip() for issue in issues_payload if str(issue).strip()],
        summary=str(payload.get("summary", "")).strip(),
    )


class CodeActAgent:
    def __init__(self, config: AgentConfig, client: OllamaClient) -> None:
        self.config = config
        self.client = client

    def _generate_prototype(self, prompt: str, *, model: str | None = None) -> GeneratedPrototype:
        return parse_generated_prototype(
            self.client.generate(
                SYSTEM_PROMPT,
                prompt,
                model=model,
            )
        )

    def _critique(self, user_prompt: str, files: dict[str, str], *, model: str | None = None) -> CritiqueResult:
        return parse_critique_result(
            self.client.generate(
                CRITIQUE_SYSTEM_PROMPT,
                build_critique_prompt(user_prompt, files),
                model=model,
                num_predict=600,
            )
        )

    def run(self, prompt: str) -> AgentRunResult:
        clean_prompt = prompt.strip()
        if not clean_prompt:
            raise ValueError("Prompt is required.")

        steps: list[AgentStep] = []
        committed_files: dict[str, str] = {}

        generated = self._generate_prototype(
            build_generation_prompt(clean_prompt),
        )
        files = generated.files
        validation_issues = validate_workspace(files)
        steps.append(
            AgentStep(
                index=1,
                action="generate",
                rationale="Generate the browser prototype files from the prompt.",
                observation=generated.summary or "Generated browser prototype files.",
                validation_issues=validation_issues.copy(),
            )
        )

        critique_issues: list[str] = []
        critique_summary = ""
        if not validation_issues:
            critique = self._critique(clean_prompt, files)
            critique_issues = critique.issues if not critique.passed else []
            critique_summary = critique.summary or (
                "Prototype matches the request." if critique.passed else "Prototype needs revision."
            )
            steps.append(
                AgentStep(
                    index=2,
                    action="critique",
                    rationale="Review the generated prototype against the user request before accepting it.",
                    observation=critique_summary,
                    validation_issues=critique_issues.copy(),
                )
            )

        issues_to_fix = validation_issues or critique_issues
        if issues_to_fix:
            repaired = self._generate_prototype(
                build_repair_prompt(clean_prompt, files, issues_to_fix),
            )
            files = repaired.files
            validation_issues = validate_workspace(files)
            steps.append(
                AgentStep(
                    index=len(steps) + 1,
                    action="repair",
                    rationale="Rewrite the prototype once to fix the concrete issues found in the first pass.",
                    observation=repaired.summary or "Rewrote the browser prototype files.",
                    validation_issues=validation_issues.copy(),
                )
            )

            final_issues = validation_issues.copy()
            if not final_issues:
                final_critique = self._critique(clean_prompt, files)
                if not final_critique.passed:
                    final_issues = final_critique.issues
                steps.append(
                    AgentStep(
                        index=len(steps) + 1,
                        action="review",
                        rationale="Double-check the repaired prototype before accepting it.",
                        observation=final_critique.summary or (
                            "Repaired prototype matches the request."
                            if final_critique.passed
                            else "Repaired prototype still needs work."
                        ),
                        validation_issues=final_issues.copy(),
                    )
                )

            if final_issues and self.config.fallback_model and self.config.fallback_model != self.config.model:
                fallback = self._generate_prototype(
                    build_repair_prompt(clean_prompt, files, final_issues),
                    model=self.config.fallback_model,
                )
                files = write_workspace_files(self.config.workspace_dir, fallback.files)
                validation_issues = validate_workspace(files)
                steps.append(
                    AgentStep(
                        index=len(steps) + 1,
                        action="fallback",
                        rationale="Retry the prototype with a stronger fallback model after the first model still produced weak output.",
                        observation=fallback.summary or f"Rewrote the prototype using {self.config.fallback_model}.",
                        validation_issues=validation_issues.copy(),
                    )
                )

                if not validation_issues:
                    fallback_critique = self._critique(
                        clean_prompt,
                        files,
                        model=self.config.fallback_model,
                    )
                    validation_issues = [] if fallback_critique.passed else fallback_critique.issues
                    steps.append(
                        AgentStep(
                            index=len(steps) + 1,
                            action="review",
                            rationale="Review the fallback-model output before accepting it.",
                            observation=fallback_critique.summary or (
                                "Fallback output matches the request."
                                if fallback_critique.passed
                                else "Fallback output still needs work."
                            ),
                            validation_issues=validation_issues.copy(),
                        )
                    )
                else:
                    validation_issues = validation_issues.copy()
            else:
                validation_issues = final_issues
        else:
            validation_issues = []

        success = not validation_issues
        if success:
            committed_files = write_workspace_files(self.config.workspace_dir, files)
        else:
            committed_files = {}

        return AgentRunResult(
            success=success,
            committed=success,
            prompt=clean_prompt,
            output_dir=self.config.workspace_dir,
            files=committed_files or files,
            steps=steps,
            validation_issues=validation_issues,
        )
