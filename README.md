# Dungeon Council

Мультиагентный мастер текстовых НРИ по SRD 5.1. **Арбитр** сверяет заявку со справочником и проводит
механику через детерминированный **MCP-движок**. **Рассказчик** превращает проверенный результат в сцену.
Кампании и журнал вызовов сохраняются в SQLite.

Версия MVP v0.3 (12.12.2026): новая светлая тема, 2D-атлас с зумом и панорамированием, агент вынесен
в `.kostyl`, а ядро оставлено тонкой прослойкой под будущий merge.

Спека: [docs/SDD.md](docs/SDD.md) · План: [docs/PLAN.md](docs/PLAN.md) · Баланс: [docs/BALANCE.md](docs/BALANCE.md) ·
Демо: [docs/DEMO.md](docs/DEMO.md) · Доска: [docs/BOARD.md](docs/BOARD.md)

## Что уже есть

| Блок | Содержимое |
|---|---|
| Герои | 4 готовых: Брам (воин 3), Лира (волшебница 1), Тень (плут 2), Агнесса (жрец 2) |
| Кампании | 2 сценария, 15 локаций: «Пропавшая сестра» и «Украденный гримуар» |
| Бестиарий | 14 монстров CR 1/8–2, уязвимости, тактика стаи, мультиатаки |
| Механика | атаки, дальнобойные атаки, заклинания, лечение, спасброски, скрытая атака, изгнание нежити, зелья, отдых, добыча, XP |
| Правила | 40 цитируемых блоков в `data/rules/srd_core.md` |
| Интерфейс | светлая «архивная» тема + ночной режим, три колонки, вкладки, 2D-атлас с зумом/паном/фуллскрином, SSE-этапы, «Повторить» |
| API | каталог, кампании, SSE-ход, журнал, поиск правил, генерация мира, health |
| Интеграция | контракты `GameMasterAgent` / `WorldGenerator`; реализации — в `.kostyl` |
| Тесты | 38 pytest: движок, контент, API, SSE, MCP, облачный адаптер, генератор, фасад агента |

## Запуск: вставить ключ и играть

Скопируйте `.env.example` в `.env` (на этой машине он уже создан и настроен на офлайн-демо). Вставьте ключ и модель:

```env
KOSTYL_API_URL=https://api.deepseek.com/v1   # или другой OpenAI-совместимый endpoint
KOSTYL_API_KEY=sk-...
KOSTYL_MODEL=deepseek-chat
```

Больше ничего менять не нужно: `DC_GM_IMPL` уже указывает на `.kostyl/egor_agent.py:GameMaster`,
а агент сам выбирает облако, если ключ задан, и офлайн-демо, если нет.

```bash
# Python 3.12
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"

uvicorn dc.api:app --host 127.0.0.1 --port 8300
```

Откройте http://127.0.0.1:8300. Без ключа интерфейс, кости и движок работают через офлайн-демо.
С ключом ход идёт через облачную модель: Арбитр → инструменты движка → Рассказчик.

## Архитектура

```
Браузер (index.html + app.js + map.js + panels.js)
  │ REST / SSE
  ▼
FastAPI (dc.api)  ──►  GameMasterAgent  ──►  .kostyl/egor_agent.py:GameMaster
  │                        │                      │
  │                        │                      ├─ облако (OpenAI-совместимый)
  │                        │                      └─ офлайн-демо (без LLM)
  │                        ▼
  │                 MCP-сервер движка (engine.py: правила и кости)
  ▼
SQLite: campaigns.state + events (журнал)
```

Мой слой (бэкенд и фронтенд) не содержит логики агента: `api.py` вызывает
`GameMasterAgent.turn()` и передаёт результат/SSE как есть. Агент и промпты живут в `.kostyl`.
Генератор мира — отдельный контракт `WorldGenerator`, заглушка в `.kostyl/damir_world.py`.

## 2D-атлас

- Кнопка «Карта» в шапке (и «Карта» в мобильном тулбаре) открывает полноэкранный атлас.
- Колесо мыши / кнопки `+` и `−` — масштаб; перетаскивание и стрелки — панорама; «Вписать» — обзор;
  «К комната» — приблизить текущую комнату.
- Клик по комнате показывает описание, выходы, врагов, добычу и замки.
- Вкладка «Сцена» показывает локальный фрагмент карты вокруг текущей комнаты; клик открывает атлас.
- Разметка комнат — `layout` в `data/locations/*.json`: `x, y, w, h`. Новые комнаты и генератор
  Дамира используют ту же схему.

## API

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/api/health` | мастер, модель, генератор |
| GET | `/api/catalog` | герои, сценарии, сложность |
| GET/POST | `/api/campaigns` | список и создание (`scenario` или `brief`) |
| GET/DELETE | `/api/campaigns/{id}` | состояние, мир, ходы, журнал / удаление |
| POST | `/api/campaigns/{id}/turn` | ход; `Accept: text/event-stream` → SSE |
| GET | `/api/campaigns/{id}/journal` | MCP и ходы |
| GET | `/api/rules` | поиск правил |
| POST | `/api/worlds/preview` | предпросмотр мира |

SSE: `stage`, `tool`, `verdict`, `narration`, `state`, `error`, `done`.

## Структура

```
src/dc/
  engine.py          правила и кости; единственное место изменения состояния
  mcp_server.py      публикация движка как MCP-инструментов
  tools_client.py    MCP-клиент, скрытие campaign_id
  contracts.py       GameMasterAgent / WorldGenerator
  factory.py         загрузка реализаций module:Class или путь.py:Class
  content.py         реестр контента и сложности
  models.py          pydantic-схемы
  llm.py             транспорт Ollama + LLMError/extract_json
  api.py             FastAPI + SSE + статика
  web/               index.html, styles.css, app.js, panels.js, map.js
.kostyl/
  egor_agent.py      фасад: облако при ключе, демо без ключа
  game_master.py     оркестратор Арбитр+Рассказчик (заглушка Егора)
  prompts.py         промпты
  cloud_llm.py       OpenAI-совместимый клиент
  offline_demo.py    детерминированный демо-мастер
  damir_world.py     генератор мира + fallback
data/                герои, локации, бестиарий, предметы, заклинания, правила
tests/               38 тестов
```

## Тесты

```bash
pytest -q          # 38 passed
ruff check src tests eval .kostyl
```

## Ограничения

- Один игрок, один персонаж; нет мультиплеера и авторизации.
- Нет тактической сетки, дальностей, концентрации и death saves.
- Eval single vs multi на Ollama не перезапускался в этой среде; см. `docs/EVAL.md`.
- Долговременная память — журнал и последние 6 ходов; «летопись» в бэклоге.

## Лицензии

Код — MIT. Правила в `data/rules/` пересказывают SRD 5.1 © Wizards of the Coast,
опубликованный под [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/).
