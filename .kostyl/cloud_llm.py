"""Облачный LLM-клиент (OpenAI-совместимый) для временных реализаций в .kostyl.

Читает .env:
  KOSTYL_API_URL   — база, например https://api.deepseek.com/v1 или https://openrouter.ai/api/v1
  KOSTYL_API_KEY   — ключ
  KOSTYL_MODEL     — модель, например deepseek-flash (дешёвая) или deepseek-chat
  KOSTYL_TIMEOUT   — таймаут, секунды (по умолчанию 120)

Ядро про этот файл не знает: он подключается через DC_CHAT_IMPL или DC_GM_IMPL.
"""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

import httpx

from dc.llm import LLMError

log = logging.getLogger("dc.kostyl.cloud")


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


class CloudChat:
    def __init__(self, base_url: str | None = None, api_key: str | None = None, model: str | None = None):
        self.base_url = (base_url or _env("KOSTYL_API_URL", "https://api.deepseek.com/v1")).rstrip("/")
        self.api_key = api_key or _env("KOSTYL_API_KEY")
        self.model = model or _env("KOSTYL_MODEL") or "deepseek-flash"
        self.timeout = float(_env("KOSTYL_TIMEOUT", "120"))
        self.max_tokens = int(_env("KOSTYL_MAX_TOKENS", "1024") or "0")
        # Запасные модели того же ключа: при 429 (лимит в минуту) запрос сразу уходит следующей.
        self.fallback_models = [m.strip() for m in _env("KOSTYL_FALLBACK_MODELS").split(",") if m.strip()]
        self._cooldown: dict[str, float] = {}
        self.client = httpx.AsyncClient(timeout=self.timeout)

    async def aclose(self) -> None:
        await self.client.aclose()

    def describe(self) -> dict[str, Any]:
        return {"kind": "cloud", "model": self.model, "url": self.base_url,
                "configured": bool(self.api_key)}

    async def health(self) -> dict[str, Any]:
        if not self.api_key:
            return {"ok": False, **self.describe(), "detail": "KOSTYL_API_KEY не задан в .env"}
        try:
            r = await self.client.get(f"{self.base_url}/models", timeout=4,
                                      headers={"Authorization": f"Bearer {self.api_key}"})
            if r.status_code == 401:
                return {"ok": False, **self.describe(), "detail": "ключ отклонён (401)"}
            return {"ok": True, **self.describe(), "detail": "ключ задан"}
        except httpx.HTTPError as e:
            return {"ok": False, **self.describe(), "detail": f"endpoint недоступен: {e}"}

    # ---------- OpenAI <-> Ollama ----------
    @staticmethod
    def _messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        pending: list[tuple[str, str]] = []
        idx = 0
        for m in messages:
            role = m.get("role")
            if role == "assistant" and m.get("tool_calls"):
                calls = []
                for tc in m["tool_calls"]:
                    fn = tc.get("function", {})
                    args = fn.get("arguments")
                    if not isinstance(args, str):
                        args = json.dumps(args or {}, ensure_ascii=False)
                    cid = tc.get("id") or f"call_{idx}"
                    idx += 1
                    call = {"id": cid, "type": "function", "function": {"name": fn.get("name", ""), "arguments": args}}
                    if tc.get("extra_content"):
                        call["extra_content"] = tc["extra_content"]
                    calls.append(call)
                    pending.append((fn.get("name", ""), cid))
                assistant = {"role": "assistant", "content": m.get("content") or None, "tool_calls": calls}
                if "reasoning_content" in m:
                    assistant["reasoning_content"] = m.get("reasoning_content") or ""
                out.append(assistant)
            elif role == "tool":
                name = m.get("tool_name") or ""
                cid = None
                for i, (n, c) in enumerate(pending):
                    if n == name:
                        cid = c
                        pending.pop(i)
                        break
                if cid is None and pending:
                    cid = pending.pop(0)[1]
                out.append({"role": "tool", "tool_call_id": cid or "call_0",
                            "content": m.get("content", "")})
            else:
                message = {"role": role, "content": m.get("content", "")}
                if role == "assistant" and "reasoning_content" in m:
                    message["reasoning_content"] = m.get("reasoning_content") or ""
                out.append(message)
        return out

    async def chat(self, model: str, messages: list[dict[str, Any]], tools: list[dict] | None = None,
                   fmt: str | None = None, temperature: float = 0.3, retries: int = 2) -> dict[str, Any]:
        if not self.api_key:
            raise LLMError("KOSTYL_API_KEY не задан: заполните .env или включите офлайн-демо (.kostyl/offline_demo.py)")
        body: dict[str, Any] = {
            "model": self.model,
            "messages": self._messages(messages),
            "temperature": temperature,
            "stream": False,
        }
        if self.max_tokens > 0:
            body["max_tokens"] = self.max_tokens
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        if fmt == "json":
            body["response_format"] = {"type": "json_object"}
        last: Exception | None = None
        now = time.monotonic()
        chain = [m for m in [self.model, *self.fallback_models] if self._cooldown.get(m, 0) <= now]
        chain = chain or [self.model]
        attempt = 0
        while attempt <= retries:
            body["model"] = chain[0]
            t0 = time.perf_counter()
            try:
                r = await self.client.post(f"{self.base_url}/chat/completions", json=body,
                                           headers={"Authorization": f"Bearer {self.api_key}",
                                                    "Content-Type": "application/json"})
                if r.status_code == 400 and "response_format" in body and "response_format" in r.text:
                    body.pop("response_format", None)
                    continue
                if r.status_code == 429 and len(chain) > 1:
                    self._cooldown[chain[0]] = time.monotonic() + 60
                    log.warning("cloud_rate_limited model=%s -> %s", chain[0], chain[1])
                    chain.pop(0)
                    continue
                if r.status_code >= 400:
                    try:
                        payload = r.json()
                        if isinstance(payload, list):  # Gemini: [{"error": {...}}]
                            payload = payload[0] if payload else {}
                        err = (payload or {}).get("error") or {} if isinstance(payload, dict) else {}
                        detail = (err.get("message") if isinstance(err, dict) else None) or r.text
                    except ValueError:
                        detail = r.text
                    raise LLMError(f"облако {r.status_code}: {str(detail)[:500]}")
                data = r.json()
                choice = (data.get("choices") or [{}])[0].get("message") or {}
                msg: dict[str, Any] = {"role": "assistant", "content": choice.get("content") or ""}
                if "reasoning_content" in choice:
                    msg["reasoning_content"] = choice.get("reasoning_content") or ""
                calls = choice.get("tool_calls") or []
                if calls:
                    msg["tool_calls"] = []
                    for tc in calls:
                        fn = tc.get("function", {})
                        args = fn.get("arguments")
                        if isinstance(args, str):
                            try:
                                args = json.loads(args)
                            except json.JSONDecodeError:
                                args = {}
                        call: dict[str, Any] = {"function": {"name": fn.get("name", ""), "arguments": args or {}}}
                        if tc.get("id"):
                            call["id"] = tc["id"]
                        if tc.get("extra_content"):
                            call["extra_content"] = tc["extra_content"]  # Gemini 3: thought_signature
                        msg["tool_calls"].append(call)
                usage = data.get("usage") or {}
                msg["_meta"] = {"model": body["model"], "latency_s": round(time.perf_counter() - t0, 2),
                                "prompt_tokens": usage.get("prompt_tokens"),
                                "completion_tokens": usage.get("completion_tokens")}
                log.info("cloud_call %s", json.dumps(msg["_meta"]))
                return msg
            except (httpx.HTTPError, ValueError, LLMError) as e:
                last = e
                log.warning("cloud_call_failed attempt=%d err=%s", attempt, e)
                attempt += 1
                if attempt <= retries:
                    import asyncio

                    await asyncio.sleep(1.5 * (attempt + 1))
        raise LLMError(f"облачная модель недоступна: {last}")


class ArtistChat(CloudChat):
    """Клиент для агента-Художника: своя (более сильная) модель и свои запасные модели того же ключа.

    KOSTYL_ARTIST_API_URL / _API_KEY / _MODEL (по умолчанию — как у мастера),
    KOSTYL_ARTIST_FALLBACK_MODELS (по умолчанию KOSTYL_FALLBACK_MODELS).
    Подключается ядром через DC_SCENE_CHAT_IMPL=.kostyl/cloud_llm.py:ArtistChat.
    """

    def __init__(self) -> None:
        # Свой endpoint/ключ (например, Gemini), пока мастер работает на другом провайдере (например, DeepSeek)
        super().__init__(base_url=_env("KOSTYL_ARTIST_API_URL") or None, api_key=_env("KOSTYL_ARTIST_API_KEY") or None,
                         model=_env("KOSTYL_ARTIST_MODEL") or None)
        fb = _env("KOSTYL_ARTIST_FALLBACK_MODELS")
        if fb:
            self.fallback_models = [m.strip() for m in fb.split(",") if m.strip()]


class CloudEmbedder:
    """OpenAI-совместимые /embeddings (например, Gemini gemini-embedding-001) — для RAG по спрайтам.

    KOSTYL_EMBED_API_URL / _API_KEY / _MODEL; по умолчанию — endpoint и ключ Художника, затем мастера.
    Подключается ядром через DC_EMBED_IMPL=.kostyl/cloud_llm.py:CloudEmbedder.
    """

    def __init__(self) -> None:
        self.base_url = (_env("KOSTYL_EMBED_API_URL") or _env("KOSTYL_ARTIST_API_URL") or _env("KOSTYL_API_URL")).rstrip("/")
        self.api_key = _env("KOSTYL_EMBED_API_KEY") or _env("KOSTYL_ARTIST_API_KEY") or _env("KOSTYL_API_KEY")
        self.model = _env("KOSTYL_EMBED_MODEL", "gemini-embedding-001")
        self.name = f"cloud-{self.model}"

    async def embed(self, texts: list[str]) -> list[list[float]]:
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(f"{self.base_url}/embeddings", json={"model": self.model, "input": texts},
                             headers={"Authorization": f"Bearer {self.api_key}"})
            if r.status_code >= 400:
                raise LLMError(f"эмбеддинги {r.status_code}: {r.text[:200]}")
            data = sorted(r.json()["data"], key=lambda d: d.get("index", 0))
            return [d["embedding"] for d in data]
