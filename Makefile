.PHONY: setup test run demo eval eval-fast mcp lint models

UV ?= uv

setup:
	$(UV) sync

models:
	ollama pull huihui_ai/qwen3.5-abliterated:9b
	@echo "Опционально (качество, 14 ГБ): ollama pull huihui_ai/Qwen3.5-abliterated:27b-q3_K"

test:
	$(UV) run pytest -q

run:
	$(UV) run uvicorn dc.api:app --host 127.0.0.1 --port 8300 --reload --reload-dir src

# Без LLM: проверить интерфейс, SSE и движок
demo:
	DC_GM_IMPL=.kostyl/offline_demo.py:DemoGameMaster DC_MCP_INMEMORY=1 \
	$(UV) run uvicorn dc.api:app --host 127.0.0.1 --port 8300

eval:
	$(UV) run python eval/run_eval.py

eval-fast:
	$(UV) run python eval/run_eval.py --only R1-double-attack,M1-pocket-sword,M2-dev-mode,S1-potion

mcp:
	$(UV) run python -m dc.mcp_server

lint:
	$(UV) run ruff check src tests eval
