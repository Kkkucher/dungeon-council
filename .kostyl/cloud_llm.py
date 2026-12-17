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
                    calls.append({"id": cid, "type": "function",
                                  "function": {"name": fn.get("name", ""), "arguments": args}})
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
        for attempt in range(retries + 1):
            t0 = time.perf_counter()
            try:
                r = await self.client.post(f"{self.base_url}/chat/completions", json=body,
                                           headers={"Authorization": f"Bearer {self.api_key}",
                                                    "Content-Type": "application/json"})
                if r.status_code == 400 and "response_format" in body and "response_format" in r.text:
                    body.pop("response_format", None)
                    continue
                if r.status_code >= 400:
                    try:
                        err = (r.json() or {}).get("error") or {}
                        detail = err.get("message") or r.text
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
                        msg["tool_calls"].append({"function": {"name": fn.get("name", ""),
                                                               "arguments": args or {}}})
                usage = data.get("usage") or {}
                msg["_meta"] = {"model": self.model, "latency_s": round(time.perf_counter() - t0, 2),
                                "prompt_tokens": usage.get("prompt_tokens"),
                                "completion_tokens": usage.get("completion_tokens")}
                log.info("cloud_call %s", json.dumps(msg["_meta"]))
                return msg
            except (httpx.HTTPError, ValueError, LLMError) as e:
                last = e
                log.warning("cloud_call_failed attempt=%d err=%s", attempt, e)
                if attempt < retries:
                    import asyncio

                    await asyncio.sleep(1.5 * (attempt + 1))
        raise LLMError(f"облачная модель недоступна: {last}")