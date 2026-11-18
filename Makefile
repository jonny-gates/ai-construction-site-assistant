SHELL := /bin/bash
COMPOSE := docker compose
COMPOSE_ALL := docker compose --profile langfuse
RUN := uv run --all-packages

.DEFAULT_GOAL := help

.PHONY: help setup up up-lite down logs ps build migrate migration seed fmt fmt-check lint typecheck test check eval prompts-push trace-test psql nuke

help: ## Show targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

setup: ## Create .env (with generated Langfuse secrets) and sync Python deps
	@if [ ! -f .env ]; then \
		cp .env.example .env; \
		perl -pi -e 's/pk-lf-local-CHANGEME/pk-lf-local-'"$$(openssl rand -hex 16)"'/; \
		            s/sk-lf-local-CHANGEME/sk-lf-local-'"$$(openssl rand -hex 16)"'/; \
		            s/CHANGEME_PASSWORD/'"$$(openssl rand -hex 12)"'/; \
		            s/CHANGEME_NEXTAUTH/'"$$(openssl rand -hex 32)"'/; \
		            s/CHANGEME_SALT/'"$$(openssl rand -hex 32)"'/; \
		            s/CHANGEME_ENCRYPTION/'"$$(openssl rand -hex 32)"'/' .env; \
		echo "Created .env with generated Langfuse secrets. Add ANTHROPIC_API_KEY and OPENAI_API_KEY."; \
	else \
		echo ".env already exists, leaving it alone."; \
	fi
	uv sync --all-packages

up: ## Start everything, Langfuse included
	$(COMPOSE_ALL) up -d --build --wait

up-lite: ## Start the app only (db, migrate, api, ui)
	$(COMPOSE) up -d --build --wait

down: ## Stop everything
	$(COMPOSE_ALL) down

logs: ## Tail logs: make logs s=api
	$(COMPOSE_ALL) logs -f $(s)

ps: ## Show service status
	$(COMPOSE_ALL) ps

build: ## Rebuild the api and ui images
	$(COMPOSE) build api ui

migrate: ## alembic upgrade head in the container
	$(COMPOSE) run --rm migrate alembic upgrade head

migration: ## Autogenerate a migration: make migration m="add records"
	@test -n "$(m)" || (echo 'usage: make migration m="message"' && exit 1)
	$(COMPOSE) run --rm migrate alembic revision --autogenerate -m "$(m)"

seed: ## Load demo photos and voice notes through the API (M5)
	@echo "make seed arrives in M5"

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

prompts-push: ## Sync agent/prompts/ to Langfuse prompt management (M5)
	@echo "make prompts-push arrives in M5"

trace-test: ## Send one test call to Claude and one to OpenAI, traced in Langfuse
	$(COMPOSE) exec api python -m site_api.llm.trace_test

psql: ## psql shell in db
	$(COMPOSE) exec db psql -U $${POSTGRES_USER:-app} -d $${POSTGRES_DB:-site_assistant}

nuke: ## down -v after confirmation; deletes all data
	@read -p "This deletes all volumes (database, media, Langfuse). Continue? [y/N] " a && [ "$$a" = "y" ]
	$(COMPOSE_ALL) down -v
