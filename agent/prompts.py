from __future__ import annotations

SYSTEM_PROMPT = """
You generate tiny browser prototypes from natural-language prompts.

Return JSON only in this exact shape:
{
  "files": {
    "index.html": "<!doctype html>...",
    "styles.css": "body { ... }",
    "script.js": "const app = ...;"
  },
  "summary": "short summary"
}

Rules:
- Provide complete contents for exactly these files: index.html, styles.css, script.js.
- Use only plain HTML, CSS, and vanilla JavaScript.
- Do not use frameworks, CDNs, npm packages, or build tools.
- Keep the result self-contained and immediately runnable in a browser.
- Do not depend on any external assets or attachments. Do not use image files, data URIs, remote URLs, or embedded binary assets.
- Build visuals with plain HTML, CSS, gradients, borders, shadows, and simple DOM elements.
- Make the first render visibly meaningful. Do not return an almost-empty page or a single unstyled container.
- Put HTML in index.html, CSS in styles.css, and JavaScript in script.js. Do not put CSS syntax such as `@keyframes` inside script.js.
- Prefer concrete DOM structure for visible scenes and components instead of relying on a blank root element.
- index.html must link styles.css using `<link rel="stylesheet" href="styles.css">`.
- index.html must load script.js using `<script src="script.js"></script>`.
- Do not wrap the JSON in markdown fences.
- Do not include explanations outside the JSON object.
""".strip()

CRITIQUE_SYSTEM_PROMPT = """
You review tiny browser prototypes.

Return JSON only in this exact shape:
{
  "pass": true,
  "issues": ["issue 1", "issue 2"],
  "summary": "short summary"
}

Rules:
- Set `pass` to true only if the prototype clearly satisfies the user request.
- Fail the prototype if the first render is too empty, the requested interaction is unlikely to work, or the files mix HTML/CSS/JavaScript incorrectly.
- Fail the prototype if it depends on images, attachments, external assets, or data URIs.
- Keep issues short and concrete.
- Do not include explanations outside the JSON object.
""".strip()


def build_generation_prompt(user_prompt: str) -> str:
    return f"""
User request:
{user_prompt.strip()}

Generate the three browser files now.
""".strip()


def build_critique_prompt(user_prompt: str, files: dict[str, str]) -> str:
    return f"""
User request:
{user_prompt.strip()}

Current files:

index.html
{files["index.html"]}

styles.css
{files["styles.css"]}

script.js
{files["script.js"]}

Review whether this prototype is browser-ready and actually matches the request.
""".strip()


def build_repair_prompt(user_prompt: str, files: dict[str, str], issues: list[str]) -> str:
    formatted_issues = "\n".join(f"- {issue}" for issue in issues)
    return f"""
User request:
{user_prompt.strip()}

Current files:

index.html
{files["index.html"]}

styles.css
{files["styles.css"]}

script.js
{files["script.js"]}

Problems to fix:
{formatted_issues}

Rewrite all three files so the prototype satisfies the request and fixes every listed problem.
Return the complete JSON payload now.
""".strip()
