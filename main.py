from __future__ import annotations

import argparse
import sys
import time

from agent.config import load_config
from agent.loop import CodeActAgent
from agent.ollama import OllamaClient, OllamaError
from agent.tools import open_in_browser, start_preview_server


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate a simple browser prototype from a terminal prompt."
    )
    parser.add_argument("--prompt", help="Prompt to send to the agent.")
    parser.add_argument("--model", help="Ollama model to use.")
    parser.add_argument("--port", type=int, help="Preview server port.")
    parser.add_argument("--workspace", help="Directory where generated files are written.")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Generate files and exit without starting the preview server.",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not open the preview URL automatically.",
    )
    return parser.parse_args()


def prompt_from_terminal() -> str:
    try:
        return input("Prompt: ").strip()
    except EOFError:
        return ""


def print_run_summary(result) -> None:
    print()
    print("Agent trace")
    print("-----------")
    for step in result.steps:
        print(f"{step.index}. {step.action}")
        print(f"   rationale: {step.rationale}")
        print(f"   observation: {step.observation}")
        if step.validation_issues:
            print("   validation:")
            for issue in step.validation_issues:
                print(f"   - {issue}")

    print()
    print(f"Output directory: {result.output_dir}")
    print("Generated files:")
    for name in sorted(result.files):
        print(f"- {name}")
    if not result.committed:
        print("Workspace update: rejected candidate output; existing workspace files were left unchanged.")


def main() -> int:
    args = parse_args()
    prompt = (args.prompt or prompt_from_terminal()).strip()

    if not prompt:
        print("A prompt is required.")
        return 1

    config = load_config(
        model_override=args.model,
        port_override=args.port,
        workspace_override=args.workspace,
    )
    client = OllamaClient(
        url=config.ollama_url,
        model=config.model,
        timeout_seconds=config.timeout_seconds,
    )
    agent = CodeActAgent(config, client)

    try:
        result = agent.run(prompt)
    except (OllamaError, RuntimeError, ValueError) as exc:
        print(f"Agent failed: {exc}")
        return 1

    print_run_summary(result)

    if not result.success:
        print()
        print("The agent stopped before the prototype validated cleanly.")
        return 1

    if args.once:
        return 0

    server = start_preview_server(result.output_dir, config.preview_port)
    print()
    print(f"Preview URL: {server.url}")
    print("Press Ctrl+C to stop the preview server.")

    if not args.no_browser:
        open_in_browser(server.url)

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print()
        print("Stopping preview server...")
        server.stop()
        return 0


if __name__ == "__main__":
    sys.exit(main())
