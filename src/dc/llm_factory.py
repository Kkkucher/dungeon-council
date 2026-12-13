"""Фабрика LLM-клиента: Ollama (по умолчанию) или облачный OpenAI-совместимый провайдер."""

from __future__ import annotations

from .cloud_llm import OpenAICompatChat
from .config import settings
from .llm import OllamaChat

CLOUD_PROVIDERS = {"openai", "openai-compatible", "openai_compat", "cloud", "deepseek", "openrouter",
                   "gemini", "groq"}


def create_chat(provider: str | None = None) -> OllamaChat | OpenAICompatChat:
    name = (provider or settings.provider or "ollama").strip().lower()
    if name in CLOUD_PROVIDERS:
        return OpenAICompatChat()
    return OllamaChat()
