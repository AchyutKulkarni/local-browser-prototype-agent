from __future__ import annotations

import http.client
import json
import socket
from dataclasses import dataclass
from urllib import error, request


class OllamaError(RuntimeError):
    """Raised when the local Ollama request fails."""


@dataclass
class OllamaClient:
    url: str
    model: str
    timeout_seconds: int

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        model: str | None = None,
        num_predict: int = 1200,
    ) -> str:
        payload = json.dumps(
            {
                "model": model or self.model,
                "system": system_prompt,
                "prompt": user_prompt,
                "format": "json",
                "stream": False,
                "options": {
                    "temperature": 0.2,
                    "top_p": 0.9,
                    "num_predict": num_predict,
                },
            }
        ).encode("utf-8")

        req = request.Request(
            self.url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with request.urlopen(req, timeout=self.timeout_seconds) as response:
                body = json.loads(response.read().decode("utf-8"))
        except (TimeoutError, socket.timeout) as exc:
            raise OllamaError(
                f"Ollama timed out after {self.timeout_seconds} seconds. Increase OLLAMA_TIMEOUT_SECONDS, use a faster model such as `gemma3:1b`, or simplify the prompt."
            ) from exc
        except http.client.RemoteDisconnected as exc:
            raise OllamaError(
                "Ollama closed the connection unexpectedly. Retry the request or restart `ollama serve`."
            ) from exc
        except error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise OllamaError(f"Ollama returned HTTP {exc.code}: {body}") from exc
        except error.URLError as exc:
            raise OllamaError(
                "Could not reach Ollama. Start it with `ollama serve` and confirm the local API is reachable."
            ) from exc

        text = str(body.get("response", "")).strip()
        if not text:
            text = str(body.get("thinking", "")).strip()
        if not text:
            raise OllamaError("Ollama returned an empty response.")

        return text
