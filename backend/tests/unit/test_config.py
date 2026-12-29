import pytest
from pydantic import ValidationError

from novasearch.config import Environment, Settings

DATABASE = "postgresql+asyncpg://nova:a-long-enough-password@db/nova"
REDIS = "redis://redis:6379/0"
KEY_HASH = "a" * 64


def make(**overrides: object) -> Settings:
    required = {
        "database_url": DATABASE,
        "redis_url": REDIS,
        "opensearch_url": "http://opensearch:9200",
    }
    return Settings(**{**required, **overrides})


def test_connection_strings_never_appear_in_repr() -> None:
    assert "a-long-enough-password" not in repr(make())


@pytest.mark.parametrize("url", ["postgresql://nova:hunter2@db/nova", "hunter2"])
def test_rejects_unusable_database_url_without_leaking_it(url: str) -> None:
    with pytest.raises(ValidationError) as error:
        make(database_url=url)
    assert "hunter2" not in str(error.value)


def test_production_accepts_safe_settings() -> None:
    assert make(environment=Environment.PRODUCTION, admin_key_sha256=KEY_HASH)


def test_production_requires_admin_key() -> None:
    with pytest.raises(ValidationError, match="NOVA_ADMIN_KEY_SHA256"):
        make(environment=Environment.PRODUCTION)


def test_production_rejects_short_database_password() -> None:
    with pytest.raises(ValidationError, match="at least 16 characters") as error:
        make(
            environment=Environment.PRODUCTION,
            admin_key_sha256=KEY_HASH,
            database_url="postgresql+asyncpg://nova:hunter2@db/nova",
        )
    assert "hunter2" not in str(error.value)


def test_rejects_plain_key_in_place_of_hash() -> None:
    with pytest.raises(ValidationError, match="admin_key_sha256"):
        make(admin_key_sha256="my-plain-admin-key")


def test_empty_environment_variable_means_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NOVA_ADMIN_KEY_SHA256", "")
    assert make().admin_key_sha256 is None
