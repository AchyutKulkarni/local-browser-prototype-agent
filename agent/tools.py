from __future__ import annotations

import contextlib
import re
import socket
import subprocess
import tempfile
import threading
import webbrowser
from dataclasses import dataclass
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .types import REQUIRED_FILES


def ensure_workspace(workspace_dir: Path) -> None:
    workspace_dir.mkdir(parents=True, exist_ok=True)


def sanitize_file_content(content: str) -> str:
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text + "\n"


def _extract_inline_blocks(html: str, tag_name: str) -> tuple[str, list[str]]:
    pattern = re.compile(rf"<{tag_name}\b[^>]*>([\s\S]*?)</{tag_name}>", flags=re.IGNORECASE)
    blocks = [match.group(1).strip() for match in pattern.finditer(html) if match.group(1).strip()]
    cleaned = pattern.sub("", html)
    return cleaned, blocks


def _remove_wrapper_tags(text: str, tag_name: str) -> str:
    text = re.sub(rf"(?is)<{tag_name}\b[^>]*>", "", text)
    text = re.sub(rf"(?is)</{tag_name}>", "", text)
    return text


def _ensure_html_shell(html: str) -> str:
    document = html.strip()
    if not document:
        document = "<!DOCTYPE html><html><head></head><body></body></html>"

    if "<!doctype html" not in document.lower():
        document = "<!DOCTYPE html>\n" + document

    if "<html" not in document.lower():
        document = f"<html><head></head><body>{document}</body></html>"

    if "<head" not in document.lower():
        document = document.replace("<html>", "<html><head></head>", 1)

    if "<body" not in document.lower():
        if "</head>" in document.lower():
            document = re.sub(r"(?i)</head>", "</head><body></body>", document, count=1)
        else:
            document = document.replace("<html>", "<html><head></head><body></body>", 1)

    if "</head>" not in document.lower():
        document = document.replace("<head>", "<head></head>", 1)

    if "</body>" not in document.lower():
        document = document.replace("</html>", "</body></html>")

    return document


def _ensure_asset_tags(html: str) -> str:
    document = html

    if 'href="styles.css"' not in document and "href='styles.css'" not in document:
        if "</head>" in document.lower():
            document = re.sub(
                r"(?i)</head>",
                '  <link rel="stylesheet" href="styles.css">\n</head>',
                document,
                count=1,
            )
        else:
            document = document.replace("<head>", '<head>\n  <link rel="stylesheet" href="styles.css">', 1)

    if 'src="script.js"' not in document and "src='script.js'" not in document:
        if "</body>" in document.lower():
            document = re.sub(
                r"(?i)</body>",
                '  <script src="script.js"></script>\n</body>',
                document,
                count=1,
            )
        else:
            document = document + '\n<script src="script.js"></script>\n'

    return document


def _body_has_initial_structure(html: str) -> bool:
    match = re.search(r"(?is)<body\b[^>]*>(.*?)</body>", html)
    if not match:
        return False

    body_content = match.group(1)
    body_without_scripts = re.sub(r"(?is)<script\b[^>]*>.*?</script>", "", body_content)
    body_without_comments = re.sub(r"(?is)<!--.*?-->", "", body_without_scripts)
    body_text = re.sub(r"(?is)<[^>]+>", "", body_without_comments).strip()
    body_tags = re.findall(r"(?is)<([a-z][a-z0-9-]*)\b", body_without_comments)
    visible_tags = [tag for tag in body_tags if tag.lower() not in {"script", "style", "meta", "link"}]

    return bool(body_text or visible_tags)


def _find_disallowed_asset_issues(html: str, css: str, js: str) -> list[str]:
    issues: list[str] = []
    combined = "\n".join([html, css, js])

    if re.search(r"(?is)<img\b|<picture\b|<source\b[^>]+srcset=|<image\b", html):
        issues.append("Do not use image tags or picture/source assets. Build visuals with HTML and CSS only.")

    if re.search(r"(?i)data:image/", combined):
        issues.append("Do not use embedded image data URIs or binary image assets.")

    if re.search(r"(?i)url\(\s*['\"]?(?:https?:|data:|blob:|/|\.?/|[^)]+\.(?:png|jpe?g|gif|webp|svg|avif|ico))", css):
        issues.append("Do not reference image URLs or attached assets in CSS.")

    if re.search(r"(?i)\b(?:src|href)\s*=\s*['\"][^'\"]+\.(?:png|jpe?g|gif|webp|svg|avif|ico)\b", html):
        issues.append("Do not reference image files in HTML.")

    if re.search(r"(?i)\bnew\s+Image\s*\(|\bdrawImage\s*\(|createElement\(\s*['\"]img['\"]\s*\)", js):
        issues.append("Do not create or draw image assets in JavaScript.")

    if re.search(r"(?i)\b(?:fetch|XMLHttpRequest)\b[\s\S]{0,120}\.(?:png|jpe?g|gif|webp|svg|avif|ico)\b", js):
        issues.append("Do not fetch image assets in JavaScript.")

    return issues


def normalize_generated_files(files: dict[str, str]) -> dict[str, str]:
    html = sanitize_file_content(files["index.html"])
    css = sanitize_file_content(_remove_wrapper_tags(files["styles.css"], "style"))
    js = sanitize_file_content(_remove_wrapper_tags(files["script.js"], "script"))

    html, style_blocks = _extract_inline_blocks(html, "style")
    html, script_blocks = _extract_inline_blocks(html, "script")

    css = "\n\n".join(block for block in [*style_blocks, css.strip()] if block).strip()
    js = "\n\n".join(block for block in [*script_blocks, js.strip()] if block).strip()
    html = _ensure_asset_tags(_ensure_html_shell(html))

    return {
        "index.html": sanitize_file_content(html),
        "styles.css": sanitize_file_content(css or "body {\n  margin: 0;\n}\n"),
        "script.js": sanitize_file_content(js or "document.addEventListener('DOMContentLoaded', () => {});\n"),
    }


def write_workspace_files(workspace_dir: Path, files: dict[str, str]) -> dict[str, str]:
    ensure_workspace(workspace_dir)

    for name in REQUIRED_FILES:
        if name not in files:
            raise ValueError(f"Model response is missing required file: {name}")

    normalized_files = normalize_generated_files(files)
    written: dict[str, str] = {}
    for name in REQUIRED_FILES:
        content = normalized_files[name]
        (workspace_dir / name).write_text(content, encoding="utf-8")
        written[name] = content
    return written


def validate_workspace(files: dict[str, str]) -> list[str]:
    issues: list[str] = []
    for name in REQUIRED_FILES:
        if not files.get(name, "").strip():
            issues.append(f"{name} is missing or empty.")

    html = files.get("index.html", "")
    css = files.get("styles.css", "")
    js = files.get("script.js", "")

    if html and "<!doctype html" not in html.lower():
        issues.append("index.html should include a doctype.")
    if html and "styles.css" not in html:
        issues.append("index.html should link styles.css.")
    if html and "script.js" not in html:
        issues.append("index.html should load script.js.")
    if html and "<body" not in html.lower():
        issues.append("index.html should include a body element.")
    if html and not _body_has_initial_structure(html):
        issues.append("index.html should include initial visible body content, not just script-driven rendering.")
    if any("```" in content for content in files.values()):
        issues.append("Generated files should not contain markdown fences.")
    if css and re.search(r"(?i)</style>|<style\b", css):
        issues.append("styles.css should contain CSS only.")
    if js and re.search(r"(?i)</script>|<script\b", js):
        issues.append("script.js should contain JavaScript only.")
    if js and "@keyframes" in js:
        issues.append("script.js appears to contain CSS animations. Move CSS into styles.css.")
    if js and re.search(r"(?m)^\s*([.#][\w-]+|\w[\w-]*)\s*\{", js):
        issues.append("script.js appears to contain CSS rule blocks. Keep CSS in styles.css.")
    if css and re.search(r"(?m)^\s*(const|let|var|function)\b", css):
        issues.append("styles.css appears to contain JavaScript. Keep JavaScript in script.js.")

    issues.extend(_find_disallowed_asset_issues(html, css, js))

    js_syntax_issue = _validate_javascript_syntax(js)
    if js_syntax_issue:
        issues.append(js_syntax_issue)

    deduped_issues: list[str] = []
    seen: set[str] = set()
    for issue in issues:
        if issue not in seen:
            deduped_issues.append(issue)
            seen.add(issue)

    return deduped_issues


def _validate_javascript_syntax(js: str) -> str | None:
    if not js.strip():
        return None

    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as handle:
        handle.write(js)
        path = Path(handle.name)

    try:
        result = subprocess.run(
            ["node", "--check", str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return None
    finally:
        path.unlink(missing_ok=True)

    if result.returncode == 0:
        return None

    error_text = (result.stderr or result.stdout).strip().splitlines()
    message = error_text[0].strip() if error_text else "JavaScript syntax check failed."
    return f"script.js has invalid JavaScript syntax: {message}"


def pick_port(preferred_port: int) -> int:
    with contextlib.closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", preferred_port))
            return preferred_port
        except OSError:
            sock.bind(("127.0.0.1", 0))
            return int(sock.getsockname()[1])


@dataclass
class PreviewServer:
    url: str
    httpd: ThreadingHTTPServer
    thread: threading.Thread

    def stop(self) -> None:
        self.httpd.shutdown()
        self.thread.join(timeout=2)


def start_preview_server(workspace_dir: Path, preferred_port: int) -> PreviewServer:
    ensure_workspace(workspace_dir)
    port = pick_port(preferred_port)
    handler = partial(SimpleHTTPRequestHandler, directory=str(workspace_dir))
    httpd = ThreadingHTTPServer(("127.0.0.1", port), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return PreviewServer(
        url=f"http://127.0.0.1:{port}/index.html",
        httpd=httpd,
        thread=thread,
    )


def open_in_browser(url: str) -> None:
    webbrowser.open(url, new=1)
