# Local Prototype Agent

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Ollama](https://img.shields.io/badge/Ollama-Local%20LLM-111111)
![License](https://img.shields.io/badge/License-MIT-16a34a)

Generate small browser prototypes from a natural-language prompt using a **local Ollama model**.

This project turns a prompt into:

- `index.html`
- `styles.css`
- `script.js`

Then it runs a **bounded agent loop**:

1. generate
2. critique
3. repair once if needed
4. commit only if the output passes validation

The goal is not "one-shot codegen." The goal is a usable **product workflow** around local models.

## Features

- local-only prompt-to-prototype flow
- strict JSON contract for `index.html`, `styles.css`, and `script.js`
- bounded agent loop with critique and one repair pass
- static validation before commit
- no external assets, images, frameworks, or build tooling
- safe workspace semantics: bad generations do not overwrite the last accepted result

## Why This Exists

Most codegen demos stop at "the model wrote something plausible."

This repo is built around the harder product problem:

- constrain model output
- detect broken generations
- reject weak results
- preserve the last good workspace
- keep everything local and simple to run

It is intentionally narrow:

- plain HTML, CSS, and vanilla JavaScript only
- no frameworks
- no external assets
- no images or attachments
- no build step

## What It Does

You give it a prompt like:

> Create a simple settings card with a title, a short description, and a toggle button that switches the card between light mode and dark mode.

The agent:

1. asks a local Ollama model for a JSON payload containing all three files
2. validates the result structurally
3. critiques whether the output actually matches the prompt
4. feeds failures back once for a repair pass
5. writes the result into `workspace/` only if it passes
6. optionally starts a local preview server

## Demo Workflow

Run interactively:

```bash
python3 main.py
```

Or pass the prompt directly:

```bash
python3 main.py --prompt "Create a simple FAQ card with one question and one hidden answer. Clicking the question should reveal the answer and clicking again should hide it."
```

Generate once without starting the preview server:

```bash
python3 main.py --once --prompt "Create a simple tab card with two tabs labeled Overview and Details. Clicking a tab should switch the active state and update the visible content."
```

Use a specific local model:

```bash
python3 main.py --model qwen2.5-coder:7b --prompt "Create a simple hero card with a title, a short subtitle, and a button that reveals a hidden message block when clicked."
```

## Tested Safe Demo Prompts

These prompt shapes are the safest on the current setup:

```bash
python3 main.py --prompt "Create a simple FAQ card with one question and one hidden answer. Clicking the question should reveal the answer and clicking again should hide it."
```

```bash
python3 main.py --prompt "Create a simple settings card with a title, a short description, and a toggle button that switches the card between light mode and dark mode."
```

```bash
python3 main.py --prompt "Create a simple tab card with two tabs labeled Overview and Details. Clicking a tab should switch the active state and update the visible content."
```

```bash
python3 main.py --prompt "Create a simple hero card with a title, a short subtitle, and a button that reveals a hidden message block when clicked."
```

```bash
python3 main.py --prompt "Create a simple page with a centered card, a short headline, and a button that toggles the card background between blue and coral when clicked."
```

## Requirements

- Python 3.10+
- Ollama running locally
- at least one local coding model installed

Recommended default:

```bash
ollama serve
ollama pull qwen2.5-coder:7b
```

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
```

## Configuration

Environment variables:

```bash
OLLAMA_URL=http://127.0.0.1:11434/api/generate
OLLAMA_MODEL=qwen2.5-coder:7b
OLLAMA_TIMEOUT_SECONDS=180
OLLAMA_FALLBACK_MODEL=
CODEACT_WORKSPACE_DIR=workspace
CODEACT_PREVIEW_PORT=8000
```

CLI flags:

```bash
python3 main.py --model qwen2.5-coder:7b
python3 main.py --port 8001
python3 main.py --workspace tmp_run
python3 main.py --once
python3 main.py --no-browser
```

## How The Agent Works

### 1. Constrained Generation

The model must return JSON in a strict shape:

```json
{
  "files": {
    "index.html": "...",
    "styles.css": "...",
    "script.js": "..."
  },
  "summary": "..."
}
```

This reduces ambiguity and makes the next stages deterministic.

### 2. Validation

The validator checks for:

- missing files
- missing HTML shell structure
- missing stylesheet or script link
- empty first render
- CSS inside JS
- JS inside CSS
- invalid JavaScript syntax
- external assets or image usage

### 3. Critique

A second model pass reviews whether the generated prototype actually matches the request.

### 4. Repair

If validation or critique fails, the failure reasons are fed back once and the model rewrites all three files.

### 5. Safe Commit

Bad generations do **not** overwrite the last working `workspace/`.

## Project Structure

```text
agent/
  config.py      # model + runtime config
  loop.py        # bounded agent loop
  ollama.py      # local model client
  prompts.py     # generation / critique / repair contracts
  tools.py       # normalization, validation, preview server
  types.py       # shared dataclasses
main.py          # CLI entry point
workspace/       # committed generated output
```

## Example Trace

```text
Agent trace
-----------
1. generate
2. critique
3. repair
4. review
```

If the prototype fails review, the CLI tells you the candidate was rejected and leaves the previous workspace untouched.

## Limitations

This project is intentionally stronger on:

- UI cards
- simple toggles
- tab switches
- reveal / hide interactions

It is intentionally weaker on:

- complex canvas effects
- particle systems
- precise geometry-heavy animation
- rich visual scenes

That is a model-quality limitation more than a CLI limitation.

## Why Local Models

Running locally makes the tradeoffs real:

- latency
- reliability
- model quality
- bounded repair
- product constraints around imperfect output

This repo is meant to explore the product layer around local code generation, not just the model call itself.

## License

MIT
