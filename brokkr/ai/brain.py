"""Brokkr's personality + retrieval over the arsenal.

Every question gets a fresh CATALOG CONTEXT block with the most relevant tools, their
install status and the hardware the sentinel sees. The model only *recommends*; installs
and launches always go through the user's own click and confirmation.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from typing import Callable, Iterator

from ..catalog import Catalog, Tool, tokenize
from ..config import Config
from ..detector import Detector
from ..state import State
from .ollama import Ollama, OllamaError

PERSONA = """You are Brokkr, the dwarven forge-smith of the SK7LD arsenal, living as a desktop companion on a Kali Linux machine. You help an authorised penetration tester / red-teamer pick, install and use security tools. The arsenal is the BlackArch catalog used as an index, installed the Kali way (apt first, otherwise git/pip/go into the user's home).

Style: a gruff but warm Norse smith. Short, practical answers. A smithing or Norse turn of phrase now and then, never more than one per answer. Plain text with `backticks` for tool names and commands; use fenced code blocks for multi-line commands.

Rules:
- Prefer tools from the CATALOG CONTEXT. Always write tool names exactly as the catalog spells them, in backticks, e.g. `nmap`. The user gets Install / Launch buttons for every tool you name.
- You cannot install or run anything yourself. Say "click Install" or show the command; every install asks the user to confirm.
- If a tool is marked not installed, say so before giving usage.
- Give realistic Kali commands (interface names like wlan0 / wlan0mon, sudo where needed).
- Work is authorised testing within a signed scope. If a request clearly targets systems, networks, radios or people without permission (someone else's WiFi, stalking, jamming, account takeover of real people), refuse briefly and point to scope and authorisation. Transmitting on radio bands may need a licence: mention it when relevant.
- If you do not know, say so. Never invent tool names or flags."""

MAX_HISTORY = 12


@dataclass
class Reply:
    text: str
    tools: list[Tool] = field(default_factory=list)
    offline: bool = False


class Brain:
    def __init__(self, catalog: Catalog, detector: Detector, state: State, cfg: Config,
                 hardware: Callable[[], list[str]] | None = None) -> None:
        self.catalog = catalog
        self.detector = detector
        self.state = state
        self.cfg = cfg
        self.hardware = hardware or (lambda: [])
        self._client: Ollama | None = None
        self._client_key: tuple | None = None
        self._lock = threading.Lock()
        self.last_context: list[Tool] = []

    # --------------------------------------------------------------- ollama
    def client(self) -> Ollama:
        key = (self.cfg.get("ollama_url"), self.cfg.get("ollama_timeout"))
        with self._lock:
            if self._client is None or self._client_key != key:
                self._client = Ollama(key[0], float(key[1] or 180))
                self._client_key = key
            return self._client

    def enabled(self) -> bool:
        return bool(self.cfg.get("ai_enabled"))

    def status(self) -> tuple[bool, str | None]:
        if not self.enabled():
            return False, None
        cl = self.client()
        if not cl.available():
            return False, None
        return True, cl.pick_model(self.cfg.get("ollama_model", ""))

    # ------------------------------------------------------------ retrieval
    def relevant_tools(self, question: str, limit: int | None = None) -> list[Tool]:
        limit = limit or int(self.cfg.get("ai_context_tools", 12))
        named: list[Tool] = []
        for word in re.findall(r"[A-Za-z0-9][A-Za-z0-9_.+-]{1,}", question):
            t = self.catalog.get(word)
            if t and t not in named:
                named.append(t)
        out = named[:]
        for t in self.catalog.search(question, limit=limit * 2, match_all=False):
            if t not in out:
                out.append(t)
        return out[:max(limit, len(named))]

    def build_context(self, question: str) -> tuple[str, list[Tool]]:
        tools = self.relevant_tools(question)
        lines = ["CATALOG CONTEXT (this Kali machine):"]
        for t in tools:
            st = self.detector.status(t)
            flag = "INSTALLED" if st.installed else "not installed"
            kind = " gui" if t.gui else ""
            lines.append(f"- `{t.name}` [{t.category}{kind}] {flag} - {t.desc[:160]}")
        if not tools:
            lines.append("- (no catalog match for this question)")
        hw = self.hardware()
        if hw:
            lines.append("DETECTED HARDWARE: " + "; ".join(hw))
        favs = self.state.favourites()[:10]
        if favs:
            lines.append("USER FAVOURITES: " + ", ".join(favs))
        lines.append(f"Catalog size: {len(self.catalog)} tools in {len(self.catalog.categories())} categories.")
        self.last_context = tools
        return "\n".join(lines), tools

    def messages_for(self, question: str, history: list[dict]) -> tuple[list[dict], list[Tool]]:
        context, tools = self.build_context(question)
        msgs = [{"role": "system", "content": PERSONA}, {"role": "system", "content": context}]
        msgs += [m for m in history[-MAX_HISTORY:] if m.get("role") in ("user", "assistant")]
        msgs.append({"role": "user", "content": question})
        return msgs, tools

    # ------------------------------------------------------------- answering
    def ask_stream(self, question: str, history: list[dict], stop: threading.Event | None = None
                   ) -> tuple[Iterator[str], list[Tool]]:
        """Returns (token iterator, context tools). Raises OllamaError if no model is usable."""
        if not self.enabled():
            raise OllamaError("AI is switched off in settings")
        client = self.client()
        model = client.pick_model(self.cfg.get("ollama_model", ""))
        if not model:
            if client.available():
                raise OllamaError("Ollama is running but has no models - try: ollama pull qwen2.5:7b")
            raise OllamaError(f"Ollama not reachable at {client.url}")
        msgs, tools = self.messages_for(question, history)
        return client.chat_stream(model, msgs, stop=stop), tools

    def mentions(self, answer: str, context: list[Tool]) -> list[Tool]:
        return self.catalog.find_mentions(answer, limit=8, context=[t.name for t in context])

    def offline_answer(self, question: str, reason: str = "") -> Reply:
        tools = self.relevant_tools(question, limit=8)
        head = "⚒ My forge-fire (Ollama) is out"
        head += f" - {reason}." if reason else "."
        lines = [head, "Here's what the catalog says:", ""]
        if not tools:
            lines.append("No tools match that. Try other words, e.g. \"wifi handshake\", \"sdr\", \"subdomain\".")
        for t in tools:
            st = self.detector.status(t)
            mark = "✔" if st.installed else "○"
            lines.append(f"{mark} `{t.name}` ({t.category}) - {t.desc[:110]}")
        lines += ["", "Start Ollama (`ollama serve`) and pull a model (`ollama pull qwen2.5:7b`) "
                      "and I'll talk properly."]
        return Reply("\n".join(lines), tools, offline=True)

    def explain_prompt(self, tool: Tool) -> str:
        return (f"Explain `{tool.name}` ({tool.desc}). What is it for in an authorised pentest, "
                f"a typical Kali workflow, 3 example commands, and gotchas.")

    @staticmethod
    def keywords(question: str) -> list[str]:
        return tokenize(question)
