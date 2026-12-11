"""Minimal Ollama client on the standard library (no requests/httpx dependency)."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Iterator

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}


class OllamaError(Exception):
    pass


class Ollama:
    def __init__(self, url: str = "http://127.0.0.1:11434", timeout: float = 180) -> None:
        self.url = url.rstrip("/")
        self.timeout = timeout
        host = urllib.parse.urlparse(self.url).hostname or ""
        handlers = []
        if host in LOCAL_HOSTS or host.startswith("127."):
            handlers.append(urllib.request.ProxyHandler({}))  # never send local traffic through a proxy
        self._opener = urllib.request.build_opener(*handlers)

    def _request(self, path: str, payload: dict | None = None, timeout: float | None = None):
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(self.url + path, data=data,
                                     headers={"Content-Type": "application/json"} if data else {},
                                     method="POST" if data is not None else "GET")
        try:
            return self._opener.open(req, timeout=timeout or self.timeout)
        except urllib.error.HTTPError as exc:
            body = exc.read(2000).decode("utf-8", "replace")
            try:
                body = json.loads(body).get("error", body)
            except ValueError:
                pass
            raise OllamaError(f"Ollama HTTP {exc.code}: {body}") from None
        except (urllib.error.URLError, OSError) as exc:
            raise OllamaError(f"Ollama not reachable at {self.url} ({getattr(exc, 'reason', exc)})") from None

    def available(self) -> bool:
        try:
            with self._request("/api/tags", timeout=2.0) as resp:
                return resp.status == 200
        except OllamaError:
            return False

    def models(self) -> list[str]:
        try:
            with self._request("/api/tags", timeout=4.0) as resp:
                data = json.loads(resp.read().decode())
        except (OllamaError, ValueError):
            return []
        return sorted(m.get("name", "") for m in data.get("models", []) if m.get("name"))

    def pick_model(self, preferred: str = "") -> str | None:
        models = self.models()
        if not models:
            return None
        if preferred and preferred in models:
            return preferred
        if preferred:
            for m in models:  # "llama3.1" matches "llama3.1:8b"
                if m.split(":")[0] == preferred.split(":")[0]:
                    return m
        for fav in ("qwen2.5", "llama3.1", "llama3.2", "mistral", "gemma2", "phi3"):
            for m in models:
                if m.startswith(fav):
                    return m
        return models[0]

    def chat_stream(self, model: str, messages: list[dict], options: dict | None = None,
                    stop: threading.Event | None = None) -> Iterator[str]:
        payload = {"model": model, "messages": messages, "stream": True,
                   "options": options or {"temperature": 0.4}}
        with self._request("/api/chat", payload) as resp:
            for raw in resp:
                if stop is not None and stop.is_set():
                    return
                line = raw.strip()
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                except ValueError:
                    continue
                if chunk.get("error"):
                    raise OllamaError(str(chunk["error"]))
                piece = chunk.get("message", {}).get("content", "")
                if piece:
                    yield piece
                if chunk.get("done"):
                    return
