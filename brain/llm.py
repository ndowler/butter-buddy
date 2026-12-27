"""LLM streaming: Ollama (Qwen 3 14B Q8 default) with a mock fallback.

Exposes ``async def stream(messages) -> AsyncIterator[str]`` yielding raw text
tokens *including* emotion tags. Tag stripping happens downstream in
``tags.TagRouter`` so this layer stays a thin transport.
"""

from __future__ import annotations

import asyncio
import logging
from typing import AsyncIterator

log = logging.getLogger("buddy.llm")


class MockLLM:
    """Yields a canned, tag-rich reply token-by-token for offline testing."""

    REPLY = (
        "[curious] Oh, that's a great question! [happy] I'm doing wonderfully, "
        "thanks for asking. [neutral] What are you working on today?"
    )

    def __init__(self, reply: str | None = None, token_delay: float = 0.01) -> None:
        self.reply = reply or self.REPLY
        self.token_delay = token_delay

    async def stream(self, messages: list[dict]) -> AsyncIterator[str]:
        for word in self.reply.split(" "):
            await asyncio.sleep(self.token_delay)
            yield word + " "


class OllamaLLM:
    """Streams from a local Ollama server via its /api/chat endpoint."""

    def __init__(
        self,
        model: str = "qwen3:14b-q8_0",
        host: str = "http://127.0.0.1:11434",
        temperature: float = 0.7,
        num_predict: int = 256,
        num_ctx: int = 8192,
        keep_alive: str | int = "30m",
    ) -> None:
        import httpx  # lazy

        self.model = model
        self.host = host.rstrip("/")
        self.options = {
            "temperature": temperature,
            "num_predict": num_predict,
            "num_ctx": num_ctx,
        }
        self.keep_alive = keep_alive
        # An empty generate loads the model now, so the first turn isn't a cold
        # start, and fails here if Ollama is down or the model isn't pulled.
        httpx.post(
            f"{self.host}/api/generate",
            json={"model": model, "options": self.options, "keep_alive": keep_alive},
            timeout=httpx.Timeout(300.0, connect=5.0),
        ).raise_for_status()
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=5.0))
        log.info("Ollama LLM model=%s host=%s", model, host)

    async def stream(self, messages: list[dict]) -> AsyncIterator[str]:
        import json

        payload = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            # Reasoning models think by default: seconds of silence, and it can use
            # up num_predict before a single word is spoken.
            "think": False,
            "keep_alive": self.keep_alive,
            "options": self.options,
        }
        async with self._client.stream(
            "POST", f"{self.host}/api/chat", json=payload
        ) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line.strip():
                    continue
                obj = json.loads(line)
                tok = obj.get("message", {}).get("content", "")
                if tok:
                    yield tok
                if obj.get("done"):
                    break

    async def aclose(self) -> None:
        await self._client.aclose()


def build_llm(cfg: dict) -> object:
    backend = cfg.get("backend", "auto")
    if backend == "mock":
        return MockLLM(cfg.get("mock_reply"))
    try:
        return OllamaLLM(
            model=cfg.get("model", "qwen3:14b-q8_0"),
            host=cfg.get("host", "http://127.0.0.1:11434"),
            temperature=cfg.get("temperature", 0.7),
            num_predict=cfg.get("num_predict", 256),
            num_ctx=cfg.get("num_ctx", 8192),
            keep_alive=cfg.get("keep_alive", "30m"),
        )
    except Exception as exc:  # pragma: no cover - depends on host
        if backend == "ollama":
            raise
        log.warning("Ollama unavailable (%s); using MockLLM", exc)
        return MockLLM(cfg.get("mock_reply"))
