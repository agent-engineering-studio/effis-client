.PHONY: help check lint format typecheck test parity bench build docs notebooks lab init data demo mcp docker down
.DEFAULT_GOAL := help

# A Limen checkout with its virtualenv, for `make parity`. Only read.
LIMEN ?= ../limen

help: ## this list
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{ printf "  make %-10s %s\n", $$1, $$2 }'

check: lint typecheck test bench ## everything CI runs: lint, types, tests, benchmark

lint: ## ruff, without changing anything
	uv run ruff check
	uv run ruff format --check

format: ## let ruff rewrite what it can
	uv run ruff format
	uv run ruff check --fix

typecheck: ## mypy --strict
	uv run mypy

test: ## the tests, with coverage
	uv run pytest --cov --cov-report=term-missing

bench: ## the known cases and the faithfulness set, as recorded
	uv run python -m benchmarks.run --check
	uv run python -m benchmarks.faithful --check

parity: ## the moved functions against Limen's own (needs LIMEN=../limen)
	PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 $(LIMEN)/.venv/bin/python -m pytest tests/parity -p no:cacheprovider -q

build: ## the wheel and the sdist
	uv build

docs: ## the site, with llms.txt and the agent skill
	uv run --group docs zensical build --strict --clean
	uv run --group docs python tools/build_llms.py

notebooks: ## run every notebook again and save the results (needs the network)
	cd notebooks && uv run --all-extras --group examples jupyter nbconvert --to notebook --execute --inplace *.ipynb

lab: ## the notebooks in JupyterLab, on http://localhost:8884
	uv run --all-extras --group examples jupyter lab --port 8884 --notebook-dir notebooks

init: ## install everything and save the data of the demo (needs uv)
	sh scripts/init.sh

data: ## save today's perimeters and yearly totals of the municipality into ./data
	sh scripts/fetch-data.sh

demo: ## the page of a municipality, on http://localhost:3006 (needs uv)
	sh scripts/demo.sh

mcp: ## the MCP server over HTTP, on http://localhost:8771/mcp
	uv run --extra mcp effis-client mcp --http

docker: ## the same page with Docker alone: build the image, run it
	docker compose up --build

down: ## stop the containers and remove them
	docker compose --profile tools --profile mcp --profile notebooks down --remove-orphans
