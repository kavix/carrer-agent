"""Tests for API security controls, rate limiting, headers, and clean architecture."""

import hashlib
import hmac
import json
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from carrer_agent.api.app import create_app
from carrer_agent.api.security import SlidingWindowRateLimiter
from carrer_agent.repositories.sql_repository import SqlSafeMigrateRepository


def _make_repo(tmp_path: Path) -> SqlSafeMigrateRepository:
    repo = SqlSafeMigrateRepository(database_url=f"sqlite:///{tmp_path / 'sec.db'}")
    repo.create_tables()
    repo.seed_if_empty()
    return repo


def test_admin_endpoints_require_api_key_when_configured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Admin endpoints reject missing/wrong keys and accept valid X-API-Key or Bearer."""
    monkeypatch.setenv("SAFEMIGRATE_ADMIN_KEY", "super-secret-admin-key")
    client = TestClient(create_app(repository=_make_repo(tmp_path), mount_a2a=False))

    assert client.get("/admin/stats").status_code == 401
    assert client.get("/admin/stats", headers={"X-API-Key": "wrong"}).status_code == 401
    assert (
        client.get("/admin/stats", headers={"X-API-Key": "super-secret-admin-key"}).status_code
        == 200
    )
    assert (
        client.get(
            "/admin/stats", headers={"Authorization": "Bearer super-secret-admin-key"}
        ).status_code
        == 200
    )


def test_admin_endpoints_fail_closed_in_production_without_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Production mode refuses admin access if SAFEMIGRATE_ADMIN_KEY is not set."""
    monkeypatch.setenv("SAFEMIGRATE_ENV", "production")
    monkeypatch.delenv("SAFEMIGRATE_ADMIN_KEY", raising=False)
    client = TestClient(create_app(repository=_make_repo(tmp_path), mount_a2a=False))

    assert client.get("/admin/stats").status_code == 503


def test_whatsapp_signature_verification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """WhatsApp webhook verifies X-Hub-Signature-256 when WHATSAPP_APP_SECRET is set."""
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "wa-secret-123")
    client = TestClient(create_app(repository=_make_repo(tmp_path), mount_a2a=False))

    body = json.dumps({"text": "My sponsor took my passport!"}).encode("utf-8")
    sig = "sha256=" + hmac.new(b"wa-secret-123", body, hashlib.sha256).hexdigest()

    bad = client.post(
        "/webhook/whatsapp",
        content=body,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": "sha256=deadbeef"},
    )
    assert bad.status_code == 403

    good = client.post(
        "/webhook/whatsapp",
        content=body,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": sig},
    )
    assert good.status_code == 200
    assert good.json()["result"]["mode"] == "emergency_help"


def test_sliding_window_rate_limiter_enforces_limit() -> None:
    """Rate limiter allows up to max_requests and raises HTTP 429 afterwards."""
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
    limiter.check("1.2.3.4")
    limiter.check("1.2.3.4")
    with pytest.raises(HTTPException) as exc:
        limiter.check("1.2.3.4")
    assert exc.value.status_code == 429


def test_security_headers_and_agents_md_present(tmp_path: Path) -> None:
    """HTTP responses include security headers and repo includes AGENTS.md."""
    client = TestClient(create_app(repository=_make_repo(tmp_path), mount_a2a=False))
    resp = client.get("/health")
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["Referrer-Policy"] == "no-referrer"

    check_resp = client.post("/check/agency", json={"name": "Lanka Horizon"})
    assert check_resp.status_code == 200
    assert check_resp.headers["Cache-Control"] == "no-store"

    assert (Path(__file__).resolve().parent.parent / "AGENTS.md").is_file()
