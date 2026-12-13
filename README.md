# Dungeon Council

Мультиагентный мастер текстовых ролевых игр по правилам SRD 5.1. **Арбитр** проверяет заявки по
справочнику и проводит механику через **MCP-движок** (кости, урон, инвентарь). **Рассказчик** превращает
результат в сцену. Кампании сохраняются в SQLite. Есть одноагентный бейзлайн и eval для сравнения.

Спека: [docs/SDD.md](docs/SDD.md) · Правила для агентов-кодеров: [AGENTS.md](AGENTS.md) ·
Доска: [docs/BOARD.md](docs/BOARD.md)

## Быстрый старт
```bash
brew install ollama uv && ollama serve &   # если ещё нет
make models          # Qwen3.5-9B abliterated (6,6 ГБ)
make setup           # зависимости
make test            # 12 тестов движка и MCP
make run             # http://127.0.0.1:8300
make eval            # single против multi: нарушения правил, ошибки состояния, манипуляции
```
Модели и прочие настройки — переменные `DC_*` (см. `config.example.env`).

## Облачная модель (опционально)

По умолчанию всё работает локально на Ollama. Если локальной машины не хватает, можно
включить любой OpenAI-совместимый провайдер (DeepSeek, OpenAI, OpenRouter, Gemini, Groq) —
код агентов и движка при этом не меняется:

```bash
DC_LLM_PROVIDER=openai
DC_LLM_BASE_URL=https://api.deepseek.com/v1
DC_LLM_API_KEY=...
DC_ARBITER_MODEL=deepseek-chat
DC_NARRATOR_MODEL=deepseek-chat
```

Ключ храните в `.env` (он в `.gitignore`) и не коммитьте. Важно: при облачной модели
состояние кампании и реплики игрока уходят провайдеру, а ход перестаёт быть бесплатным —
это отступление от NFR про приватность и стоимость, только для демо/разработки.

## Архитектура
```
UI ─► FastAPI ─► Orchestrator ─► Арбитр (Qwen + MCP tools) ─► Рассказчик (Qwen, без tools)
                     │                     │
                     └── SQLite ◄── MCP-сервер движка (engine.py: правила и кости)
```

## Лицензии
Код — MIT. Правила в `data/rules/` пересказывают System Reference Document 5.1 © Wizards of the Coast,
опубликованный под [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/).
