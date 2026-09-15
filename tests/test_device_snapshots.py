from datetime import datetime
from unittest.mock import ANY, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.core.settings import settings
from app.main import app
from app.services import usage_service
from app.services.mikrotik_client import MikrotikError


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def auth_headers():
    return {"X-API-Key": settings.get_valid_api_keys()[0]}


def test_post_device_snapshots_returns_user_status_list(client, auth_headers):
    """POST /api/mikrotiks/{device_id}/snapshots must return list[InternetStatusRead]."""
    mock_statuses = [
        {
            "user_id": 1,
            "device_id": 1,
            "username": "user.one",
            "exists_on_device": True,
            "disabled": False,
            "profile": "pkg_20GB",
            "package_id": 10,
            "package_code": "20GB-30D",
            "limit_bytes": 21474836480,
            "consumed_bytes": 5368709120,
            "remaining_bytes": 16106127360,
            "active_sessions": 1,
            "valid_until": "2026-10-15T00:00:00",
            "has_conflict": False,
            "conflict_detail": None,
            "captured_at": "2026-09-15T00:00:00",
        },
        {
            "user_id": 2,
            "device_id": 1,
            "username": "user.two",
            "exists_on_device": True,
            "disabled": True,
            "profile": "pkg_10GB",
            "package_id": 11,
            "package_code": "10GB-15D",
            "limit_bytes": 10737418240,
            "consumed_bytes": 10737418240,
            "remaining_bytes": 0,
            "active_sessions": 0,
            "valid_until": "2026-09-14T00:00:00",
            "has_conflict": True,
            "conflict_detail": "Expected quota does not match",
            "captured_at": "2026-09-15T00:00:00",
        },
    ]

    with patch("app.services.usage_service.capture_device_snapshots", return_value=mock_statuses):
        response = client.post("/api/mikrotiks/1/snapshots", headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 2
        assert data[0]["username"] == "user.one"
        assert data[0]["limit_bytes"] == 21474836480
        assert data[0]["remaining_bytes"] == 16106127360
        assert data[1]["username"] == "user.two"
        assert data[1]["has_conflict"] is True


def test_get_device_snapshots_endpoint(client, auth_headers):
    """GET /api/mikrotiks/{device_id}/snapshots must return cached/refreshed list."""
    mock_statuses = [
        {
            "user_id": 1,
            "device_id": 1,
            "username": "user.one",
            "exists_on_device": True,
            "disabled": False,
            "profile": "pkg_20GB",
            "package_id": 10,
            "package_code": "20GB-30D",
            "limit_bytes": 21474836480,
            "consumed_bytes": 5368709120,
            "remaining_bytes": 16106127360,
            "active_sessions": 0,
            "valid_until": None,
            "has_conflict": False,
            "conflict_detail": None,
            "captured_at": "2026-09-15T00:00:00",
        }
    ]

    with patch("app.services.usage_service.get_device_users_status", return_value=mock_statuses) as mock_fn:
        # Default refresh=False
        resp = client.get("/api/mikrotiks/1/snapshots", headers=auth_headers)
        assert resp.status_code == 200
        mock_fn.assert_called_with(ANY, device_id=1, refresh=False)
        assert len(resp.json()) == 1

        # With refresh=True
        resp_refresh = client.get("/api/mikrotiks/1/snapshots?refresh=true", headers=auth_headers)
        assert resp_refresh.status_code == 200
        mock_fn.assert_called_with(ANY, device_id=1, refresh=True)


def test_capture_device_snapshots_service_logic():
    """Verify that capture_device_snapshots invokes refresh_user_status per user and returns list."""
    mock_db = MagicMock()
    mock_device = MagicMock(id=1)
    mock_device.name = "test-router"
    mock_client = MagicMock()
    mock_client.list_users.return_value = [{"name": "alice"}]

    mock_mapping = MagicMock(user_id=10, mikrotik_username="alice")
    mock_mapping.user.id = 10
    mock_mapping.user.username = "alice"

    # Query chain mocking
    mock_db.query.return_value.filter.return_value.all.side_effect = [
        [mock_mapping],  # Initial mappings
        [],               # Active BPMS users (no extra)
        [mock_mapping],  # All mappings re-queried
    ]

    sample_status = {
        "user_id": 10,
        "device_id": 1,
        "username": "alice",
        "exists_on_device": True,
        "disabled": False,
        "profile": "pkg_standard",
        "package_id": 1,
        "package_code": "PKG-STD",
        "limit_bytes": 1000,
        "consumed_bytes": 100,
        "remaining_bytes": 900,
        "active_sessions": 1,
        "valid_until": None,
        "has_conflict": False,
        "conflict_detail": None,
        "captured_at": datetime.utcnow(),
    }

    with patch("app.services.device_service.get_device", return_value=mock_device), \
         patch("app.services.device_service.get_client", return_value=mock_client), \
         patch("app.services.usage_service.refresh_user_status", return_value=sample_status) as mock_refresh:

        result = usage_service.capture_device_snapshots(mock_db, device_id=1)

        assert isinstance(result, list)
        assert len(result) == 1
        assert result[0]["username"] == "alice"
        assert result[0]["limit_bytes"] == 1000
        mock_refresh.assert_called_once_with(
            mock_db,
            user_id=10,
            device_id=1,
            store_snapshot=True,
        )


def test_capture_device_snapshots_router_down_returns_502(client, auth_headers):
    """When MikroTik router is offline, capture_device_snapshots must raise 502."""
    mock_device = MagicMock(id=1)
    mock_device.name = "offline-router"
    mock_client = MagicMock()
    mock_client.list_users.side_effect = MikrotikError("Connection timed out")

    with patch("app.services.device_service.get_device", return_value=mock_device), \
         patch("app.services.device_service.get_client", return_value=mock_client):

        response = client.post("/api/mikrotiks/1/snapshots", headers=auth_headers)
        assert response.status_code == 502
        assert "Cannot connect to MikroTik device 'offline-router'" in response.json()["detail"]
