"""Тонкий клиент Ollama /api/chat с поддержкой tool calling, ретраями и замером токенов."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any

import httpx

from .config import settings

log = logging.getLogger("dc.llm")


class LLMError(RuntimeError):
    pass


class OllamaChat:
    def __init__(self, base_url: str | None = None, timeout: float | None = None):
        self.base_url = (base_url or settings.ollama_url).rstrip("/")
        self.client = httpx.AsyncClient(timeout=timeout or settings.llm_timeout)
        self._no_think: set[str] = set()

    async def aclose(self) -> None:
        await self.client.aclose()

    def describe(self) -> dict[str, Any]:
        return {"kind": "ollama", "model": settings.narrator_model, "url": self.base_url}

    async def health(self) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=3) as c:
                tags = (await c.get(f"{self.base_url}/api/tags")).json()
            names = {m.get("name") for m in tags.get("models", [])}
            ok = settings.narrator_model in names
            return {"ok": ok, **self.describe(),
                    "detail": "модель найдена" if ok else f"модель {settings.narrator_model} не загружена"}
        except httpx.HTTPError as e:
            return {"ok": False, **self.describe(), "detail": f"Ollama недоступна: {e}"}

    async def chat(self, model: str, messages: list[dict[str, Any]], tools: list[dict] | None = None,
                   fmt: str | None = None, temperature: float = 0.3, retries: int = 2) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": model, "messages": messages, "stream": False,
            "options": {"num_ctx": settings.num_ctx, "temperature": temperature},
        }
        if model not in self._no_think:
            body["think"] = False
        if tools:
            body["tools"] = tools
        if fmt:
            body["format"] = fmt
        last: Exception | None = None
        for attempt in range(retries + 1):
            t0 = time.perf_counter()
            try:
                r = await self.client.post(f"{self.base_url}/api/chat", json=body)
                if r.status_code == 400 and "think" in r.text and "think" in body:
                    self._no_think.add(model)
                    body.pop("think")
                    continue
                r.raise_for_status()
                data = r.json()
                msg = data.get("message", {})
                msg["_meta"] = {
                    "model": model, "latency_s": round(time.perf_counter() - t0, 2),
                    "prompt_tokens": data.get("prompt_eval_count"), "completion_tokens": data.get("eval_count"),
                }
                log.info("llm_call %s", json.dumps(msg["_meta"]))
                return msg
            except (httpx.HTTPError, ValueError) as e:
                last = e
                log.warning("llm_call_failed model=%s attempt=%d err=%s", model, attempt, e)
                await asyncio.sleep(1.5 * (attempt + 1))
        raise LLMError(f"Ollama недоступна или модель {model} не отвечает: {last}")


def extract_json(text: str) -> dict[str, Any] | None:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL)
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


class OllamaEmbedder:
    """Локальные эмбеддинги через Ollama /api/embed (по умолчанию bge-m3) — для RAG по спрайтам."""

    def __init__(self, model: str | None = None, base_url: str | None = None):
        self.model = model or settings.embed_model
        self.name = f"ollama-{self.model}"
        self.base_url = (base_url or settings.ollama_url).rstrip("/")

    async def embed(self, texts: list[str]) -> list[list[float]]:
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(f"{self.base_url}/api/embed", json={"model": self.model, "input": texts})
            r.raise_for_status()
            return r.json()["embeddings"]
