.PHONY: check lint format typecheck test parity build docs

# A Limen checkout with its virtualenv, for `make parity`. Only read.
LIMEN ?= ../limen

check: lint typecheck test

lint:
	uv run ruff check
	uv run ruff format --check

format:
	uv run ruff format
	uv run ruff check --fix

typecheck:
	uv run mypy

test:
	uv run pytest --cov --cov-report=term-missing

# The moved functions against Limen's own, with Limen's interpreter and these sources.
parity:
	PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 $(LIMEN)/.venv/bin/python -m pytest tests/parity -p no:cacheprovider -q

build:
	uv build

docs:
	uv run --group docs zensical build --strict --clean
