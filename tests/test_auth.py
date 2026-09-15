"""Unit and integration tests for API authentication."""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.settings import settings
from app.main import app


@pytest.fixture
def client():
    return TestClient(app)


def test_health_endpoint_is_public(client):
    """The /health endpoint must always be accessible without authentication."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "app": settings.app_name}


def test_api_without_auth_returns_401(client):
    """Protected API endpoints must reject requests with missing credentials."""
    response = client.get("/api/mikrotiks")
    assert response.status_code == 401
    assert "WWW-Authenticate" in response.headers
    body = response.json()
    assert "detail" in body
    assert "Authentication required" in body["detail"]


def test_api_with_invalid_api_key_header_returns_401(client):
    """Protected API endpoints must reject requests with invalid X-API-Key header."""
    response = client.get("/api/mikrotiks", headers={"X-API-Key": "completely-invalid-key"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid API key"


def test_api_with_invalid_bearer_token_returns_401(client):
    """Protected API endpoints must reject requests with invalid Bearer token."""
    response = client.get(
        "/api/mikrotiks",
        headers={"Authorization": "Bearer completely-invalid-key"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid API key"


def test_api_with_valid_api_key_header_succeeds(client):
    """Protected API endpoints must accept requests with valid X-API-Key header."""
    valid_key = settings.get_valid_api_keys()[0]
    response = client.get("/api/mikrotiks", headers={"X-API-Key": valid_key})
    assert response.status_code == 200


def test_api_with_valid_bearer_token_succeeds(client):
    """Protected API endpoints must accept requests with valid Bearer token."""
    valid_key = settings.get_valid_api_keys()[0]
    response = client.get(
        "/api/mikrotiks",
        headers={"Authorization": f"Bearer {valid_key}"},
    )
    assert response.status_code == 200


def test_api_keys_multi_support(client):
    """System must support multiple valid API keys (e.g. for BPMS, CRM, and key rotation)."""
    with patch.object(settings, "api_key", "primary-key"), patch.object(
        settings, "api_keys", "bpms-client-1, crm-client-2"
    ):
        # Primary key works
        resp1 = client.get("/api/mikrotiks", headers={"X-API-Key": "primary-key"})
        assert resp1.status_code == 200

        # Secondary keys work
        resp2 = client.get("/api/mikrotiks", headers={"X-API-Key": "bpms-client-1"})
        assert resp2.status_code == 200

        resp3 = client.get("/api/mikrotiks", headers={"Authorization": "Bearer crm-client-2"})
        assert resp3.status_code == 200

        # Unknown key rejected
        resp4 = client.get("/api/mikrotiks", headers={"X-API-Key": "unknown-client"})
        assert resp4.status_code == 401


def test_whitespace_is_trimmed(client):
    """Leading and trailing whitespace in provided keys must be stripped gracefully."""
    with patch.object(settings, "api_key", "secret-key"):
        resp = client.get("/api/mikrotiks", headers={"X-API-Key": "   secret-key   "})
        assert resp.status_code == 200


def test_auth_disabled_mode(client):
    """When AUTH_ENABLED is False, endpoints can be accessed without authentication."""
    with patch.object(settings, "auth_enabled", False):
        response = client.get("/api/mikrotiks")
        assert response.status_code == 200


def test_openapi_schema_contains_security(client):
    """OpenAPI schema must declare APIKeyHeader and HTTPBearer schemes on protected routes."""
    schema = client.get("/openapi.json").json()
    schemes = schema["components"]["securitySchemes"]
    assert "APIKeyHeader" in schemes
    assert "HTTPBearer" in schemes

    # /health has no security requirements
    assert "security" not in schema["paths"]["/health"]["get"]

    # /api/mikrotiks has security requirements
    assert "security" in schema["paths"]["/api/mikrotiks"]["get"]
