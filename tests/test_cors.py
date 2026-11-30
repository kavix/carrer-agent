"""Tests for configurable CORS middleware (issue #69)."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from carrer_agent.api.app import DEFAULT_DEV_CORS_ORIGINS, create_app
from carrer_agent.repositories.sql_repository import SqlSafeMigrateRepository

_UNSET: Any = object()


def _make_repo(tmp_path: Path) -> SqlSafeMigrateRepository:
    repo = SqlSafeMigrateRepository(database_url=f"sqlite:///{tmp_path / 'cors.db'}")
    repo.create_tables()
    repo.seed_if_empty()
    return repo


def _client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    env: str = "development",
    origins: Any = _UNSET,
) -> TestClient:
    monkeypatch.setenv("SAFEMIGRATE_ENV", env)
    if origins is _UNSET:
        monkeypatch.delenv("SAFEMIGRATE_CORS_ORIGINS", raising=False)
    else:
        monkeypatch.setenv("SAFEMIGRATE_CORS_ORIGINS", origins)
    return TestClient(create_app(repository=_make_repo(tmp_path), mount_a2a=False))


def _preflight(client: TestClient, origin: str) -> Any:
    return client.options(
        "/health",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type, x-api-key, authorization",
        },
    )


def test_dev_default_allows_local_ui_origins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unset in development allows the local safemigrate-ui origins."""
    client = _client(tmp_path, monkeypatch)

    for origin in DEFAULT_DEV_CORS_ORIGINS:
        response = _preflight(client, origin)
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == origin

        methods = response.headers["access-control-allow-methods"]
        assert {"GET", "POST", "OPTIONS"} <= set(methods.split(", "))

        allowed_headers = response.headers["access-control-allow-headers"].lower()
        assert "content-type" in allowed_headers
        assert "x-api-key" in allowed_headers
        assert "authorization" in allowed_headers


def test_simple_request_includes_allow_origin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Non-preflight browser requests also receive Access-Control-Allow-Origin."""
    client = _client(tmp_path, monkeypatch)
    origin = DEFAULT_DEV_CORS_ORIGINS[0]

    response = client.get("/health", headers={"Origin": origin})

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


def test_unknown_origin_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Origins outside the allowlist get no CORS approval."""
    client = _client(tmp_path, monkeypatch)

    response = _preflight(client, "https://evil.example")

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_env_allowlist_is_trimmed_and_normalized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Comma-separated origins are stripped and trailing slashes removed."""
    client = _client(
        tmp_path,
        monkeypatch,
        origins=" https://app.example , https://admin.example/ ",
    )

    for origin in ("https://app.example", "https://admin.example"):
        response = _preflight(client, origin)
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == origin

    assert _preflight(client, "https://other.example").status_code == 400


def test_production_fails_closed_without_allowlist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Production with no configured origins allows none."""
    client = _client(tmp_path, monkeypatch, env="production")

    for origin in DEFAULT_DEV_CORS_ORIGINS:
        response = _preflight(client, origin)
        assert response.status_code == 400
        assert "access-control-allow-origin" not in response.headers


def test_production_uses_explicit_allowlist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Production allows exactly the configured origins."""
    client = _client(
        tmp_path,
        monkeypatch,
        env="production",
        origins="https://app.example",
    )

    response = _preflight(client, "https://app.example")
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://app.example"

    assert _preflight(client, "https://evil.example").status_code == 400


def test_empty_value_disables_cors_in_development(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An explicitly empty allowlist overrides the development defaults."""
    client = _client(tmp_path, monkeypatch, origins="")

    response = _preflight(client, DEFAULT_DEV_CORS_ORIGINS[0])
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_wildcard_origin_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A wildcard would silently open production CORS, so refuse to start."""
    monkeypatch.setenv("SAFEMIGRATE_ENV", "production")
    monkeypatch.setenv("SAFEMIGRATE_CORS_ORIGINS", "*")

    with pytest.raises(ValueError, match="explicit origins"):
        create_app(repository=_make_repo(tmp_path), mount_a2a=False)
