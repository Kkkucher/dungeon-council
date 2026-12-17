# .kostyl — временные реализации Егора и Дамира

Нужна, чтобы **играть уже сейчас** и потом заменить заглушки настоящими агентами без правок ядра.
Ядро (FastAPI + UI) — тонкая прослойка: оно вызывает `GameMasterAgent.turn()` и отдаёт результат.

## Как играть

В корне лежит `.env`. Вставьте:

```env
KOSTYL_API_URL=https://api.deepseek.com/v1   # любой OpenAI-совместимый endpoint
KOSTYL_API_KEY=sk-...
KOSTYL_MODEL=deepseek-flash
```

Ничего больше менять не нужно. `egor_agent.py:GameMaster` при наличии ключа поднимает
`game_master.py:Orchestrator` (Арбитр + Рассказчик) с `cloud_llm.py:CloudChat`; без ключа —
`offline_demo.py:DemoGameMaster`.

## Что внутри

| Файл | Роль |
|---|---|
| `cloud_llm.py` | OpenAI-совместимый клиент: tools, JSON, ретраи, возврат `reasoning_content` в tool-loop |
| `game_master.py` | граф хода multi/single, tool loop, SSE-события |
| `prompts.py` | промпты Арбитра, Рассказчика и бейзлайна |
| `egor_agent.py` | фасад: облако при ключе, демо без ключа |
| `offline_demo.py` | детерминированный демо-мастер без LLM |
| `damir_world.py` | генератор мира по описанию + fallback на шаблон |

## Замена на настоящие реализации

1. Егор кладёт пакет, например `egor/game_master.py:GameMaster`, и в `.env`:
   `DC_GM_IMPL=egor.game_master:GameMaster`. Контракт — `dc.contracts.GameMasterAgent`.
2. Дамир кладёт `damir/world.py:WorldGenerator` и ставит
   `DC_WORLD_IMPL=damir.world:WorldGenerator`. Контракт — `dc.contracts.WorldGenerator`.
3. Удалите `.kostyl` и строки с `.kostyl` в `.env`.

## Ограничения

- Облачная модель должна поддерживать tool calling. Если нет — работает демо, но не агент.
- Fallback Дамира не генерирует мир, а адаптирует шаблон: только для проверки UI.
- Это не финальный код Егора и Дамира; промпты и граф можно переписать.