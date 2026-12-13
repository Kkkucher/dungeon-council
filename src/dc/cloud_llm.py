"""Облачный LLM-адаптер с OpenAI-совместимым API.

Опциональная альтернатива OllamaChat: DeepSeek, OpenAI, OpenRouter, Groq, Gemini
(OpenAI-compatible endpoint) и любой другой совместимый провайдер.
Включается переменной DC_LLM_PROVIDER; по умолчанию всё остаётся на Ollama.

Наружу отдаёт тот же интерфейс и те же «олламовские» сообщения, что и OllamaChat,
поэтому оркестратор, агенты, MCP и eval не меняются.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

import httpx

from .config import settings
from .llm import LLMError

log = logging.getLogger("dc.llm.cloud")


class OpenAICompatChat:
    """POST {base_url}/chat/completions в формате OpenAI Chat Completions."""

    def __init__(self, base_url: str | None = None, api_key: str | None = None,
                 timeout: float | None = None,
                 transport: httpx.AsyncBaseTransport | None = None):
        self.base_url = (base_url if base_url is not None else settings.llm_base_url).rstrip("/")
        self.api_key = api_key if api_key is not None else settings.llm_api_key
        self.client = httpx.AsyncClient(
            timeout=timeout or settings.llm_timeout,
            transport=transport,
        )
        self._no_response_format = False

    async def aclose(self) -> None:
        await self.client.aclose()

    # ---------- конвертация сообщений ----------
    def _convert_messages(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Ollama-сообщения оркестратора → сообщения OpenAI.

        У assistant-сообщений в оркестраторе нет id вызовов, а OpenAI требует
        tool_call_id у ответов инструментов. Id генерируются детерминированно
        (call_<индекс сообщения>_<индекс вызова>), поэтому при повторной отправке
        той же истории они совпадают.
        """
        out: list[dict[str, Any]] = []
        pending: dict[str, list[str]] = {}
        for i, msg in enumerate(messages):
            role = msg.get("role", "user")
            if role == "tool":
                name = msg.get("tool_name", "")
                queue = pending.get(name) or []
                call_id = queue.pop(0) if queue else f"call_orphan_{i}"
                out.append({"role": "tool", "tool_call_id": call_id,
                            "content": str(msg.get("content") or "")})
                continue
            if role == "assistant" and msg.get("tool_calls"):
                calls = []
                for j, call in enumerate(msg["tool_calls"]):
                    fn = call.get("function", {})
                    args = fn.get("arguments", {})
                    if not isinstance(args, str):
                        args = json.dumps(args, ensure_ascii=False)
                    call_id = f"call_{i}_{j}"
                    calls.append({
                        "id": call_id,
                        "type": "function",
                        "function": {"name": fn.get("name", ""), "arguments": args},
                    })
                    pending.setdefault(fn.get("name", ""), []).append(call_id)
                out.append({"role": "assistant", "content": msg.get("content") or "",
                            "tool_calls": calls})
                continue
            out.append({"role": role, "content": msg.get("content") or ""})
        return out

    def _convert_response(self, data: dict[str, Any], model: str, latency: float) -> dict[str, Any]:
        try:
            message = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as e:
            raise LLMError(f"Неожиданный ответ провайдера: {str(data)[:300]}") from e
        out: dict[str, Any] = {"role": "assistant", "content": message.get("content") or ""}
        calls = message.get("tool_calls") or []
        if calls:
            converted = []
            for call in calls:
                fn = call.get("function") or {}
                args = fn.get("arguments")
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        pass
                converted.append({"function": {"name": fn.get("name", ""), "arguments": args}})
            out["tool_calls"] = converted
        usage = data.get("usage") or {}
        out["_meta"] = {
            "model": model,
            "latency_s": round(latency, 2),
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
        }
        return out

    # ---------- вызов ----------
    async def chat(self, model: str, messages: list[dict[str, Any]], tools: list[dict] | None = None,
                   fmt: str | None = None, temperature: float = 0.3, retries: int = 2) -> dict[str, Any]:
        if not self.base_url:
            raise LLMError(
                "DC_LLM_BASE_URL не задан. Для облачной модели укажи OpenAI-совместимый base URL, "
                "например https://api.deepseek.com/v1 или https://openrouter.ai/api/v1"
            )
        body: dict[str, Any] = {
            "model": model,
            "messages": self._convert_messages(messages),
            "temperature": temperature,
            "stream": False,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        if fmt and not self._no_response_format:
            body["response_format"] = {"type": "json_object"}
        if settings.max_new_tokens > 0:
            body["max_tokens"] = settings.max_new_tokens

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        url = f"{self.base_url}/chat/completions"
        last: Exception | None = None
        for attempt in range(retries + 1):
            t0 = time.perf_counter()
            try:
                r = await self.client.post(url, headers=headers, json=body)
                # Не все провайдеры поддерживают response_format — один раз убираем и повторяем.
                if r.status_code == 400 and fmt and "response_format" in body and "response_format" in r.text:
                    self._no_response_format = True
                    body.pop("response_format", None)
                    continue
                if r.status_code in (401, 403, 404):
                    raise LLMError(f"{self.base_url}: HTTP {r.status_code}: {r.text[:300]}")
                r.raise_for_status()
                data = r.json()
                msg = self._convert_response(data, model, time.perf_counter() - t0)
                log.info("llm_call %s", json.dumps(msg["_meta"]))
                return msg
            except LLMError:
                raise
            except (httpx.HTTPError, ValueError) as e:
                last = e
                log.warning("llm_call_failed model=%s attempt=%d err=%s", model, attempt, e)
                if attempt < retries:
                    await asyncio.sleep(1.5 * (attempt + 1))
        raise LLMError(f"Провайдер {self.base_url} недоступен или модель {model} не отвечает: {last}")
