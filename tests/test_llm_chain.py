import json

import httpx
import pytest

from dc.llm import LLMChain, LLMError, OpenAICompatChat


def test_ollama_history_converted_to_openai_with_tool_ids():
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"},
            {"role": "assistant", "content": "", "tool_calls": [
                {"function": {"name": "attack", "arguments": {"target_id": "rat1"}}},
                {"id": "x9", "function": {"name": "move", "arguments": {"location_id": "hall"}}}]},
            {"role": "tool", "tool_name": "attack", "content": "{}"},
            {"role": "tool", "tool_name": "move", "content": "{}"}]
    out = OpenAICompatChat.to_openai(msgs)
    calls = out[2]["tool_calls"]
    assert calls[0]["type"] == "function" and json.loads(calls[0]["function"]["arguments"]) == {"target_id": "rat1"}
    assert [m["tool_call_id"] for m in out[3:]] == [calls[0]["id"], "x9"]


def make(name, handler):
    return OpenAICompatChat(name, "https://example.test/v1", "k", "m",
                            client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_chain_falls_back_on_429_and_parses_tool_calls():
    def limited(req):
        return httpx.Response(429, headers={"retry-after": "60"})

    def ok(req):
        body = json.loads(req.content)
        assert body["messages"][-1]["role"] == "user" and body["model"] == "m"
        return httpx.Response(200, json={"choices": [{"message": {"content": None, "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "attack", "arguments": '{"target_id":"rat1"}'}}]}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 2}})

    a, b = make("gemini", limited), make("groq", ok)
    chain = LLMChain([a, b])
    msg = await chain.chat("ignored", [{"role": "user", "content": "бью крысу"}], tools=[{"type": "function"}])
    assert msg["tool_calls"] == [{"id": "c1", "function": {"name": "attack", "arguments": {"target_id": "rat1"}}}]
    assert msg["_meta"]["model"] == "groq:m"
    assert a.cooldown_until > 0  # провайдер с лимитом отдыхает и не дёргается следующим ходом
    msg = await chain.chat("ignored", [{"role": "user", "content": "ещё"}])
    assert msg["_meta"]["model"] == "groq:m"
    await chain.aclose()


async def test_chain_raises_when_all_fail():
    chain = LLMChain([make("a", lambda r: httpx.Response(429)), make("b", lambda r: httpx.Response(429))])
    with pytest.raises(LLMError):
        await chain.chat("m", [{"role": "user", "content": "x"}])
