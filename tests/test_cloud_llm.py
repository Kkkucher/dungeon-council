"""Тесты облачного адаптера: конвертация сообщений и ответов, ретраи, fallback JSON-режима."""

from __future__ import annotations

import json

import httpx
import pytest

from dc.cloud_llm import OpenAICompatChat
from dc.llm import LLMError


def completion(content: str = "", tool_calls: list | None = None) -> dict:
    message: dict = {"role": "assistant", "content": content}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return {"choices": [{"message": message}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 7}}


def make_chat(handler, **kwargs) -> OpenAICompatChat:
    return OpenAICompatChat(base_url="https://llm.test/v1", api_key="test-key",
                            timeout=5, transport=httpx.MockTransport(handler), **kwargs)


def test_messages_are_converted_to_openai_tool_protocol():
    chat = make_chat(lambda request: httpx.Response(500))
    messages = [
        {"role": "system", "content": "S"},
        {"role": "user", "content": "U"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "attack", "arguments": {"weapon": "длинный меч"}}}]},
        {"role": "tool", "tool_name": "attack", "content": '{"ok": true}'},
    ]
    converted = chat._convert_messages(messages)
    assert converted[0] == {"role": "system", "content": "S"}
    assert converted[1] == {"role": "user", "content": "U"}
    call = converted[2]["tool_calls"][0]
    assert call["id"] == "call_2_0"
    assert call["function"]["arguments"] == '{"weapon": "длинный меч"}'
    assert converted[3] == {"role": "tool", "tool_call_id": "call_2_0", "content": '{"ok": true}'}
    # id детерминированы: повторная конвертация той же истории даёт те же значения
    assert chat._convert_messages(messages) == converted
    asyncio_run(chat.aclose())


def test_tool_call_response_is_mapped_back_to_ollama_shape():
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://llm.test/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-key"
        body = json.loads(request.content)
        assert body["tools"][0]["function"]["name"] == "attack"
        assert body["tool_choice"] == "auto"
        return httpx.Response(200, json=completion(tool_calls=[{
            "id": "call_0", "type": "function",
            "function": {"name": "attack", "arguments": '{"weapon": "меч"}'}}]))

    async def run():
        chat = make_chat(handler)
        try:
            result = await chat.chat("test-model", [{"role": "user", "content": "бью гоблина"}],
                                     tools=[{"type": "function", "function": {
                                         "name": "attack", "description": "", "parameters": {}}}])
        finally:
            await chat.aclose()
        return result

    result = asyncio_run(run())
    assert result["role"] == "assistant"
    assert result["tool_calls"][0]["function"]["name"] == "attack"
    assert result["tool_calls"][0]["function"]["arguments"] == {"weapon": "меч"}
    assert result["_meta"]["prompt_tokens"] == 11
    assert result["_meta"]["completion_tokens"] == 7


def test_json_format_sets_response_format_and_falls_back_on_400():
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        if len(bodies) == 1:
            return httpx.Response(400, json={"error": "response_format is not supported"})
        return httpx.Response(200, json=completion(content='{"verdict": "allowed"}'))

    async def run():
        chat = make_chat(handler)
        try:
            return await chat.chat("m", [{"role": "user", "content": "верни JSON"}], fmt="json")
        finally:
            await chat.aclose()

    result = asyncio_run(run())
    assert bodies[0]["response_format"] == {"type": "json_object"}
    assert "response_format" not in bodies[1]
    assert result["content"] == '{"verdict": "allowed"}'


def test_retry_on_server_error(monkeypatch):
    attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] == 1:
            return httpx.Response(503, json={"error": "busy"})
        return httpx.Response(200, json=completion(content="ok"))

    async def no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr("dc.cloud_llm.asyncio.sleep", no_sleep)

    async def run():
        chat = make_chat(handler)
        try:
            return await chat.chat("m", [{"role": "user", "content": "hi"}], retries=1)
        finally:
            await chat.aclose()

    result = asyncio_run(run())
    assert attempts["n"] == 2
    assert result["content"] == "ok"


def test_missing_base_url_fails_on_call_with_clear_error():
    chat = OpenAICompatChat(base_url="", api_key="x")

    async def run():
        try:
            with pytest.raises(LLMError, match="DC_LLM_BASE_URL"):
                await chat.chat("m", [{"role": "user", "content": "hi"}])
        finally:
            await chat.aclose()

    asyncio_run(run())


def asyncio_run(coro):
    """Локальный запуск корутины без pytest-asyncio (тесты синхронные и наглядные)."""
    import asyncio

    return asyncio.run(coro)
