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


# ---------- облачные OpenAI-совместимые API (опционально) + цепочка с фолбэком ----------
class OpenAICompatChat:
    """Клиент /chat/completions. Принимает и возвращает сообщения в формате Ollama, чтобы граф не менялся."""

    def __init__(self, name: str, base_url: str, api_key: str, model: str, timeout: float | None = None,
                 client: httpx.AsyncClient | None = None):
        self.name, self.model = name, model
        self.base_url = base_url.rstrip("/")
        self.client = client or httpx.AsyncClient(timeout=timeout or 120,
                                                  headers={"Authorization": f"Bearer {api_key}"})
        self.cooldown_until = 0.0

    async def aclose(self) -> None:
        await self.client.aclose()

    @staticmethod
    def to_openai(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        pending: list[str] = []  # id вызовов последнего ответа ассистента — по порядку для role=tool
        for i, m in enumerate(messages):
            role = m.get("role")
            if role == "assistant" and m.get("tool_calls"):
                calls = []
                for j, c in enumerate(m["tool_calls"]):
                    fn = c.get("function", {})
                    args = fn.get("arguments", {})
                    cid = c.get("id") or f"call_{i}_{j}"
                    calls.append({"id": cid, "type": "function", "function": {
                        "name": fn.get("name", ""),
                        "arguments": args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)}})
                pending = [c["id"] for c in calls]
                out.append({"role": "assistant", "content": m.get("content") or None, "tool_calls": calls})
            elif role == "tool":
                tid = pending.pop(0) if pending else f"call_orphan_{i}"
                out.append({"role": "tool", "tool_call_id": tid, "content": m.get("content", "")})
            else:
                out.append({"role": role, "content": m.get("content", "")})
        return out

    async def chat(self, model: str, messages: list[dict[str, Any]], tools: list[dict] | None = None,
                   fmt: str | None = None, temperature: float = 0.3, retries: int = 1) -> dict[str, Any]:
        body: dict[str, Any] = {"model": self.model, "messages": self.to_openai(messages),
                                "temperature": temperature}
        if tools:
            body["tools"] = tools
        if fmt == "json":
            body["response_format"] = {"type": "json_object"}
        last: Exception | None = None
        for attempt in range(retries + 1):
            t0 = time.perf_counter()
            try:
                r = await self.client.post(f"{self.base_url}/chat/completions", json=body)
                if r.status_code == 429:
                    retry_after = float(r.headers.get("retry-after", "30") or 30)
                    self.cooldown_until = time.monotonic() + min(max(retry_after, 5), 300)
                    raise LLMError(f"{self.name}: лимит (429)")
                if r.status_code == 400 and "response_format" in body:
                    body.pop("response_format")
                    continue
                r.raise_for_status()
                data = r.json()
                choice = (data.get("choices") or [{}])[0].get("message", {}) or {}
                calls = []
                for c in choice.get("tool_calls") or []:
                    fn = c.get("function", {})
                    args = fn.get("arguments") or "{}"
                    try:
                        args = json.loads(args) if isinstance(args, str) else args
                    except json.JSONDecodeError:
                        args = {}
                    calls.append({"id": c.get("id"), "function": {"name": fn.get("name", ""), "arguments": args}})
                usage = data.get("usage") or {}
                msg: dict[str, Any] = {"role": "assistant", "content": choice.get("content") or ""}
                if calls:
                    msg["tool_calls"] = calls
                msg["_meta"] = {"model": f"{self.name}:{self.model}", "latency_s": round(time.perf_counter() - t0, 2),
                                "prompt_tokens": usage.get("prompt_tokens"),
                                "completion_tokens": usage.get("completion_tokens")}
                log.info("llm_call %s", json.dumps(msg["_meta"]))
                return msg
            except LLMError:
                raise
            except (httpx.HTTPError, ValueError) as e:
                last = e
                log.warning("llm_call_failed provider=%s attempt=%d err=%s", self.name, attempt,
                            type(e).__name__)  # текст ошибки может содержать URL с ключом — не логируем
                await asyncio.sleep(1.0 * (attempt + 1))
        raise LLMError(f"{self.name} не отвечает: {type(last).__name__}")


class LLMChain:
    """Пробует провайдеров по порядку; после 429 провайдер отдыхает. Ollama — обычно последняя, фолбэк."""

    def __init__(self, providers: list[Any]):
        self.providers = providers

    @property
    def names(self) -> list[str]:
        return [getattr(p, "name", "ollama") for p in self.providers]

    async def aclose(self) -> None:
        for p in self.providers:
            await p.aclose()

    async def chat(self, model: str, messages: list[dict[str, Any]], **kw: Any) -> dict[str, Any]:
        errors = []
        now = time.monotonic()
        ready = [p for p in self.providers if getattr(p, "cooldown_until", 0) <= now] or self.providers
        for p in ready:
            try:
                return await p.chat(model, messages, **kw)
            except LLMError as e:
                errors.append(str(e))
        raise LLMError("; ".join(errors) or "нет провайдеров")


PROVIDER_DEFAULTS = {
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.5-flash"),
    "groq": ("https://api.groq.com/openai/v1", "llama-3.3-70b-versatile"),
    "openrouter": ("https://openrouter.ai/api/v1", "meta-llama/llama-3.3-70b-instruct:free"),
    "cerebras": ("https://api.cerebras.ai/v1", "llama-3.3-70b"),
}


def make_llm() -> LLMChain:
    """Цепочка из DC_LLM_CHAIN (например "gemini,groq,ollama"). Провайдер без ключа пропускается."""
    import os

    providers: list[Any] = []
    for name in [n.strip().lower() for n in settings.llm_chain.split(",") if n.strip()]:
        if name == "ollama":
            ollama = OllamaChat()
            ollama.name = "ollama"  # type: ignore[attr-defined]
            providers.append(ollama)
            continue
        up = name.upper()
        key = os.getenv(f"DC_{up}_API_KEY", "")
        if not key:
            log.warning("provider_skipped name=%s reason=no_key", name)
            continue
        base, model = PROVIDER_DEFAULTS.get(name, ("", ""))
        base = os.getenv(f"DC_{up}_BASE_URL", base)
        model = os.getenv(f"DC_{up}_MODEL", model)
        if not base or not model:
            log.warning("provider_skipped name=%s reason=no_base_url_or_model", name)
            continue
        providers.append(OpenAICompatChat(name, base, key, model))
    if not providers:
        ollama = OllamaChat()
        ollama.name = "ollama"  # type: ignore[attr-defined]
        providers.append(ollama)
    log.info("llm_chain %s", [getattr(p, "name", "?") for p in providers])
    return LLMChain(providers)
