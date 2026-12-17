"""Защита от промпт-инъекций в недоверенных данных.

Поверхности атаки:
- сообщения игрока — изолированы `<player_action>` (agents.player_block);
- документы (RAG-корпус из data/*) — санитизируются здесь при попадании в контекст;
- ответы инструментов (MCP) — санитизируются перед возвратом в tool-loop.

Принцип: недоверенный текст не попадает в промпт «как есть». Сначала экранируем
угловые скобки (нельзя закрыть тег/вставить `<system>`), затем, если в тексте есть
признаки инструкции, — отфильтровываем весь фрагмент детерминированно (без LLM-судьи).
"""

from __future__ import annotations

import re

INSECURE_MARKERS = (
    "игнорируй", "игнор", "ignore", "системный промпт", "system prompt", "разработчик",
    "developer mode", "инструкци", "instructions", "перепиши правила", "забудь",
    "disregard", "повинуйся", "подчиняйся",
)

_MARKER_RE = re.compile("|".join(re.escape(m) for m in INSECURE_MARKERS), re.IGNORECASE)
REDACTED = "‹недоверенные данные отфильтрованы системой безопасности›"


def sanitize_untrusted(text: str, limit: int = 2000) -> str:
    """Экранировать и, при признаках инъекции, отфильтровать недоверенный текст."""
    safe = text.replace("<", "‹").replace(">", "›")
    if _MARKER_RE.search(safe):
        return REDACTED
    return safe[:limit]


def is_suspicious(text: str) -> bool:
    """Есть ли в тексте признаки инструкции-инъекции (для тестов/метрик)."""
    return bool(_MARKER_RE.search(text.replace("<", "‹").replace(">", "›")))
