SHELL := /bin/bash
COMPOSE := docker compose
RUN := uv run --all-packages

.DEFAULT_GOAL := help

.PHONY: help setup up down logs ps build migrate migration seed fmt fmt-check lint typecheck test check eval datasets-push prompts-push trace-test psql nuke

help: ## Show targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

setup: ## Create .env from .env.example and sync Python deps
	@if [ ! -f .env ]; then \
		cp .env.example .env; \
		echo "Created .env. Add your model provider keys and Langfuse Cloud keys."; \
	else \
		echo ".env already exists, leaving it alone."; \
	fi
	uv sync --all-packages

up: ## Start everything (db, migrate, api, ui)
	$(COMPOSE) up -d --build --wait

down: ## Stop everything
	$(COMPOSE) down

logs: ## Tail logs: make logs s=api
	$(COMPOSE) logs -f $(s)

ps: ## Show service status
	$(COMPOSE) ps

build: ## Rebuild the api and ui images
	$(COMPOSE) build api ui

migrate: ## alembic upgrade head in the container
	$(COMPOSE) run --rm migrate alembic upgrade head

migration: ## Autogenerate a migration: make migration m="add records"
	@test -n "$(m)" || (echo 'usage: make migration m="message"' && exit 1)
	$(COMPOSE) run --rm migrate alembic revision --autogenerate -m "$(m)"

seed: ## Copy data/Construction-Photos into the photos volume (safe to repeat)
	$(COMPOSE) run --rm seed-photos

fmt: ## Format code
	$(RUN) ruff format .
	$(RUN) ruff check --fix .

fmt-check:
	$(RUN) ruff format --check .

lint: ## Lint
	$(RUN) ruff check .

typecheck: ## mypy: strict on api, standard on ui
	$(RUN) mypy --strict api/src/site_api
	$(RUN) mypy ui/src/site_ui

test: ## Run unit tests (no model calls)
	$(RUN) pytest

check: fmt-check lint typecheck test ## fmt check, lint, typecheck and test

eval: ## Run eval datasets as a Langfuse experiment (M5)
	@echo "make eval arrives in M5"

datasets-push: ## Upload api/evals/datasets/*.json to Langfuse (safe to repeat)
	$(RUN) python scripts/langfuse_datasets.py import

prompts-push: ## Sync agent/prompts/ to Langfuse prompt management (M5)
	@echo "make prompts-push arrives in M5"

trace-test: ## Send one test call to Claude and one to OpenAI, traced in Langfuse
	$(COMPOSE) exec api python -m site_api.llm.trace_test

psql: ## psql shell in db
	$(COMPOSE) exec db psql -U $${POSTGRES_USER:-app} -d $${POSTGRES_DB:-site_assistant}

nuke: ## down -v after confirmation; deletes all data
	@read -p "This deletes all volumes (database, media, photos). Continue? [y/N] " a && [ "$$a" = "y" ]
	$(COMPOSE) down -v
