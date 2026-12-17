.PHONY: setup check lint test smoke
setup:
	uv sync --locked --python 3.12

check: lint test

lint:
	uv run --locked ruff format --check src services tests benchmarks
	uv run --locked ruff check src services tests benchmarks
	uv run --locked mypy src services

test:
	uv run --locked pytest -q

smoke:
	uv run --locked python tests/smoke/tcp_smoke.py
	uv run --locked python tests/smoke/telemetry_smoke.py
