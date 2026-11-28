"""Talk to a local model over the OpenAI-compatible chat API.

Ollama, llama.cpp's ``llama-server``, LM Studio, vLLM and others all speak
this, so the same client works with whichever one you install. Stdlib only.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Iterator

DEFAULT_URL = os.environ.get("KB_LLM_URL", "http://localhost:11434/v1")  # Ollama
DEFAULT_MODEL = os.environ.get("KB_MODEL", "qwen3:8b")


class LLMUnavailable(RuntimeError):
    pass


def chat_stream(
    messages: list[dict], model: str = DEFAULT_MODEL, base_url: str = DEFAULT_URL,
    temperature: float = 0.2, timeout: float = 600,
) -> Iterator[str]:
    body = json.dumps(
        {"model": model, "messages": messages, "stream": True, "temperature": temperature}
    ).encode()
    req = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=body,
        headers={"Content-Type": "application/json", "Authorization": "Bearer local"},
    )
    # Local server: never route through an HTTP proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        resp = opener.open(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        raise LLMUnavailable(f"model server returned {e.code}: {detail}") from e
    except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
        raise LLMUnavailable(
            f"no model server at {base_url} ({e}).\n"
            f"  Ollama:    ollama serve   then   ollama pull {model}\n"
            f"  llama.cpp: llama-server -m model.gguf --port 8080  and pass --url http://localhost:8080/v1\n"
            f"  Or use `kb search` — it needs no model at all."
        ) from e
    with resp:
        for raw in resp:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                delta = json.loads(data)["choices"][0].get("delta", {})
            except (json.JSONDecodeError, KeyError, IndexError):
                continue
            if delta.get("content"):
                yield delta["content"]
