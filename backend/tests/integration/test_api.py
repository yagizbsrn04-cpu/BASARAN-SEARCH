import json

import httpx
import pytest
from fastapi import FastAPI
from prometheus_client import REGISTRY

from conftest import ADMIN_KEY, serve
from novasearch.api.app import create_app
from novasearch.config import Settings
from novasearch.db.models import Host, Url
from novasearch.resources import Resources

pytestmark = pytest.mark.integration

STATS = "/api/v1/admin/stats"
AUTH = {"Authorization": f"Bearer {ADMIN_KEY}"}
CLOSED_PORT = "127.0.0.1:1"


def app_with(settings: Settings, **changes: object) -> FastAPI:
    return create_app(settings.model_copy(update=changes))


async def test_live(client: httpx.AsyncClient) -> None:
    response = await client.get("/health/live")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


async def test_ready_before_the_first_index_exists(client: httpx.AsyncClient) -> None:
    response = await client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "degraded",
        "checks": {"database": "up", "redis": "up", "search": "down"},
    }


async def test_without_redis_the_api_is_degraded_but_works(
    settings: Settings, resources: Resources
) -> None:
    broken = Settings(
        **{**settings.model_dump(), "redis_url": f"redis://{CLOSED_PORT}/0"},
    )
    async with serve(create_app(broken)) as client:
        ready = await client.get("/health/ready")
        assert (ready.status_code, ready.json()["status"]) == (200, "degraded")
        assert (await client.get(STATS, headers=AUTH)).status_code == 200


async def test_without_database_the_api_is_unavailable(settings: Settings) -> None:
    broken = Settings(
        **{
            **settings.model_dump(),
            "database_url": f"postgresql+asyncpg://nova:secret-word@{CLOSED_PORT}/nova",
        },
    )
    async with serve(create_app(broken)) as client:
        ready = await client.get("/health/ready")
        assert (ready.status_code, ready.json()["status"]) == (503, "unavailable")
        assert (await client.get("/health/live")).status_code == 200
        failed = await client.get(STATS, headers=AUTH)
        assert failed.status_code == 500
        assert "secret-word" not in failed.text


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "x"}])
async def test_admin_rejects_bad_credentials(
    client: httpx.AsyncClient, headers: dict[str, str]
) -> None:
    response = await client.get(STATS, headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.headers["content-type"] == "application/problem+json"


async def test_admin_is_closed_when_no_key_is_configured(
    settings: Settings, resources: Resources
) -> None:
    async with serve(app_with(settings, admin_key_sha256=None)) as client:
        assert (await client.get(STATS, headers={"Authorization": "Bearer "})).status_code == 503


async def test_stats_count_stored_rows(client: httpx.AsyncClient, resources: Resources) -> None:
    async with resources.sessions.begin() as session:
        host = Host(scheme="https", hostname="example.com", port=443)
        session.add(host)
        await session.flush()
        session.add_all([Url(host_id=host.id, url=f"https://example.com/{n}") for n in range(3)])
    response = await client.get(STATS, headers=AUTH)
    assert response.json() == {
        "hosts": 1,
        "urls": {"queued": 3, "leased": 0, "failed": 0, "excluded": 0},
        "documents": 0,
        "documents_awaiting_index": 0,
        "links": 0,
    }


async def test_rate_limit_rejects_after_burst(settings: Settings, resources: Resources) -> None:
    app = app_with(settings, rate_limit_per_second=0.1, rate_limit_burst=3)
    async with serve(app) as client:
        codes = [(await client.get(STATS, headers=AUTH)).status_code for _ in range(4)]
        assert codes == [200, 200, 200, 429]
        blocked = await client.get(STATS, headers=AUTH)
        assert 1 <= int(blocked.headers["retry-after"]) <= 10


async def test_forwarded_header_does_not_evade_rate_limit(
    settings: Settings, resources: Resources
) -> None:
    app = app_with(settings, rate_limit_per_second=0.1, rate_limit_burst=1)
    async with serve(app) as client:
        codes = [
            (
                await client.get(STATS, headers={**AUTH, "X-Forwarded-For": f"10.0.0.{n}"})
            ).status_code
            for n in range(2)
        ]
        assert codes == [200, 429]


async def test_unknown_path_returns_problem_json(client: httpx.AsyncClient) -> None:
    response = await client.get("/nope")
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json() == {"type": "about:blank", "title": "Not Found", "status": 404}


async def test_validation_error_does_not_echo_input(settings: Settings) -> None:
    app = create_app(settings)

    @app.get("/double")
    async def double(number: int) -> int:
        return number * 2

    async with serve(app) as client:
        response = await client.get("/double", params={"number": "<script>"})
    assert response.status_code == 422
    assert response.json()["errors"][0]["location"] == ["query", "number"]
    assert "script" not in response.text


async def test_crash_returns_clean_500_and_logs_the_cause(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    app = create_app(settings)

    @app.get("/crash")
    async def crash() -> None:
        raise RuntimeError("internal detail")

    async with serve(app) as client:
        response = await client.get("/crash", headers={"X-Request-ID": "trace-12345"})
    assert response.status_code == 500
    assert response.json()["request_id"] == response.headers["x-request-id"] == "trace-12345"
    assert "internal detail" not in response.text

    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    crash_line = next(line for line in lines if line["event"] == "unhandled_error")
    assert crash_line["request_id"] == "trace-12345"
    assert "internal detail" in json.dumps(crash_line)


async def test_unsafe_request_id_is_replaced(client: httpx.AsyncClient) -> None:
    response = await client.get("/health/live", headers={"X-Request-ID": 'evil" injected="1'})
    assert response.headers["x-request-id"].isalnum()


async def test_security_headers(client: httpx.AsyncClient) -> None:
    headers = (await client.get("/health/live")).headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"


async def test_metrics_use_route_templates_not_raw_paths(client: httpx.AsyncClient) -> None:
    def count(route: str, status: str) -> float:
        labels = {"method": "GET", "route": route, "status": status}
        return REGISTRY.get_sample_value("novasearch_http_requests_total", labels) or 0

    known, unmatched = count(STATS, "200"), count("unmatched", "404")
    await client.get(STATS, headers=AUTH)
    await client.get("/random-1")
    await client.get("/random-2")
    assert count(STATS, "200") == known + 1
    assert count("unmatched", "404") == unmatched + 2
    assert count("/random-1", "404") == 0
