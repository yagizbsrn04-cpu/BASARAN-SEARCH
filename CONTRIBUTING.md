# Contributing

## Setup

Install [uv](https://docs.astral.sh/uv/) and Docker. Tests need a disposable PostgreSQL, Redis and OpenSearch:

```sh
docker run -d --name nova-test-pg -p 127.0.0.1:5433:5432 \
  -e POSTGRES_USER=nova -e POSTGRES_PASSWORD=local-only -e POSTGRES_DB=nova_test postgres:16-alpine
docker run -d --name nova-test-redis -p 127.0.0.1:6380:6379 redis:7-alpine
docker run -d --name nova-test-opensearch -p 127.0.0.1:9201:9200 -e discovery.type=single-node \
  -e DISABLE_SECURITY_PLUGIN=true -e DISABLE_INSTALL_DEMO_CONFIG=true opensearchproject/opensearch:3.5.0

export NOVA_TEST_DATABASE_URL=postgresql+asyncpg://nova:local-only@127.0.0.1:5433/nova_test
export NOVA_TEST_REDIS_URL=redis://127.0.0.1:6380/15
export NOVA_TEST_OPENSEARCH_URL=http://127.0.0.1:9201

make check test
```

Browser tests run against a running site that `backend/demo/seed.py` has filled. The `site` job in
[ci.yml](.github/workflows/ci.yml) shows each step. Then:

```sh
cd frontend && npx playwright install chromium && npm run e2e
cd ../desktop && npm ci && npm run e2e   # on Linux without a screen: xvfb-run npm run e2e
```

Tests erase this database. As a safeguard they refuse to run unless its name ends in `_test`.
Without `NOVA_TEST_DATABASE_URL`, only the unit tests run.

## Pull requests

- Keep each one to a single change and explain why it is needed.
- Add a test that fails without the change.
- Test against real PostgreSQL, Redis and OpenSearch instead of mocking them.
- Commit no placeholder code. Unfinished work belongs in the roadmap or an issue.
- State a performance claim only with a benchmark that others can repeat.
- Record a significant design choice in [docs/decisions.md](docs/decisions.md).
