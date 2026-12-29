.PHONY: up down news crawl observability check test bench

up: ## Build and start the stack
	sh scripts/init-env.sh
	docker compose up --build --detach --wait web indexer markets

news: ## Follow the built-in news feeds
	docker compose run --rm crawler novasearch news-subscribe

crawl: ## Start a crawler. Set NOVA_CRAWLER_CONTACT in .env first
	docker compose --profile crawl up --build --detach crawler

observability: ## Also start Prometheus and Grafana
	docker compose --profile observability up --detach

down: ## Stop the stack and keep its data
	docker compose --profile crawl --profile observability down

check: ## Lint, format check and type check
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy
	cd frontend && npm run lint && npm run typecheck
	cd desktop && npm run lint

test: ## Needs three NOVA_TEST_* variables, see CONTRIBUTING.md
	cd backend && uv run pytest
	cd frontend && npm test
	cd desktop && npm test

bench: ## Benchmarks. Erases the test database
	cd backend && uv run python benchmarks/crawl.py && uv run python benchmarks/index.py
