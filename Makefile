# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

.PHONY: help setup dev test lint format typecheck build clean

help: ## Show available targets
	@echo "Video-T-Research development targets"
	@echo "  make setup      Install Python and web dependencies"
	@echo "  make dev        Run the CLI help"
	@echo "  make test       Run the Python test suite"
	@echo "  make lint       Run ruff, mypy, and the web typecheck"
	@echo "  make format     Format Python sources with ruff"
	@echo "  make typecheck  Run mypy"
	@echo "  make build      Build the web app, bundle it, then build the wheel/sdist"
	@echo "  make clean      Remove local build and cache artifacts"

setup:
	uv sync --all-groups
	npm --prefix web install

dev:
	uv run Video-T-Research --help

test:
	uv run pytest --cov=video_t_research.pipeline --cov=video_t_research.providers --cov=video_t_research.store --cov=video_t_research.export --cov=video_t_research.synthesis --cov=video_t_research.qa --cov-report=term-missing --cov-fail-under=80

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy
	npm --prefix web run lint

format:
	uv run ruff check --fix .
	uv run ruff format .

typecheck:
	uv run mypy

build:
	npm --prefix web run build
	uv run --no-sync python scripts/bundle_ui.py
	uv build

clean:
	uv run --no-sync python -c "import pathlib, shutil; [shutil.rmtree(p, ignore_errors=True) for p in map(pathlib.Path, ['dist', 'build', '.pytest_cache', '.mypy_cache', '.ruff_cache', 'htmlcov', 'web/dist', 'src/video_t_research/webdist']) if p.is_dir()]; [p.unlink(missing_ok=True) for p in map(pathlib.Path, ['.coverage', 'coverage.xml'])]"
