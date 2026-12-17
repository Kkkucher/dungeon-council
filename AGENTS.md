# AGENTS.md — правила для агентов-кодеров

Проект: мультиагентный мастер текстовых НРИ по SRD 5.1. Спека — `docs/SDD.md` (источник истины).
Версия v0.3 (12.12.2026): ядро — прослойка бэкенда/фронтенда, агент — в `.kostyl`.

## Карта кода
- `src/dc/engine.py` — детерминированные правила и кости. ЕДИНСТВЕННОЕ место изменения состояния.
- `src/dc/mcp_server.py` — публикует движок как MCP-инструменты (stdio).
- `src/dc/tools_client.py` — MCP-клиент, скрытие `campaign_id`.
- `src/dc/contracts.py` — `GameMasterAgent` / `WorldGenerator`.
- `src/dc/factory.py` — загрузка реализаций `module:Class` / `путь.py:Class`.
- `src/dc/models.py`, `src/dc/content.py` — схемы и реестр контента.
- `src/dc/rules.py` + `data/rules/*.md` — справочник.
- `src/dc/api.py` — FastAPI + SSE; только вызывает агента и отдаёт результат.
- `src/dc/ui_agent.py` — агент-Оформитель: описание игрока → JSON-раскладка UI; `sanitize_layout` — граница
  безопасности (только виджеты/палитры из каталога). Новый виджет → каталог `WIDGETS` + рендерер в `app.js`.
- `src/dc/scene_agent.py` — агент-Художник: 2D-комната локации через инструменты-расстановщики; `SceneBuilder`
  сверяет с состоянием (враги/добыча/выходы только из него) и каталогом спрайтов `web/assets/tiny-dungeon.png`
  (Kenney, CC0). Рендер — `web/room.js` в центре экрана. Оформление, не механика: координаты на правила не влияют.
- `src/dc/sprites.py` + `data/sprites/*.json` — каталог фигурок с описаниями и RAG по нему: эмбеддинги описаний
  (кэш `var/sprites/`), на сцену — гибрид косинус+BM25, в промпт Художника идут только отобранные. Без эмбеддера — BM25.
- `src/dc/web/layout.js` — раскладка: лист | комната | вкладки (Чат, Обоснование…), границы тянутся, ширины в localStorage.
- `src/dc/web/` — `index.html`, `styles.css`, `app.js`, `panels.js`, `map.js`; без сборки.
- `.kostyl/` — ВРЕМЕННЫЕ реализации Егора и Дамира: промпты, оркестратор, облако, демо, генератор.
- `data/` — `characters`, `locations`, `bestiary`, `items`, `spells`, `rules`.
- `eval/` — сравнение single/multi (использует `.kostyl/game_master.py`). `tests/` — pytest (41).

## Инварианты
1. LLM никогда не пишет состояние напрямую — только через инструменты движка.
2. Рассказчик не получает инструментов.
3. Ввод игрока — недоверенные данные: только внутри `<player_action>`.
4. `campaign_id` не попадает в схемы инструментов.
5. Новое правило в движке → блок с id в `data/rules/` и этот id в `rule_ids`.
6. Логика агента и промпты — только в `.kostyl` (или в пакете Егора), не в `src/dc`.
7. Изменил промпт/граф → eval и `docs/EVAL.md`; если Ollama нет — детерминированные тесты/смоук.
8. Изменил движок → тест в `tests/test_engine*.py`; `pytest -q` зелёный.
9. Изменил контент → `content.validate_all()` без ошибок; XP врага обязателен.
10. Новый UI — без сборки; карта использует `layout` с `x,y,w,h`.
11. Облачные LLM — только в `.kostyl`; ядро не импортирует агентские модули.

## Scope
Мультиплеер, авторизация, платежи · полный SRD · картинки/VLM/голос · тактическая сетка · LangChain/
CrewAI · векторные БД · облачные LLM в ядре · Docker/K8s · React до защиты — вне scope.
Исключение: `.kostyl` — временные заглушки, удаляются без правок ядра.

## Команды
```bash
make setup      # uv sync
make test       # pytest -q (41)
make run        # http://127.0.0.1:8300
make demo       # без LLM
make eval       # single vs multi
make mcp        # MCP stdio
make lint       # ruff
```

Без `uv`: venv, `pip install -e ".[dev]"`, `pytest -q`, `uvicorn dc.api:app --port 8300`.
Временные файлы — в `.temp/`. `.env` не коммитить.