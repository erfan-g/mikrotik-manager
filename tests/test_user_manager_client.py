"""Mocked unit tests for UserManagerClient.

These verify the RouterOS resource interaction logic without a live router by
faking the routeros_api surface used by the client.
"""

from datetime import datetime, timedelta

import pytest

from app.services.mikrotik_client import UserManagerClient


class FakeResource:
    """Minimal stand-in for a routeros_api Resource object."""

    def __init__(self, name: str):
        self.name = name
        self.store: dict[str, dict] = {}  # .id -> entry
        self.counter = 0
        self.calls: list[tuple[str, dict]] = []
        self.add_calls: list[dict] = []
        self.set_calls: list[dict] = []
        self.removed_ids: list[str] = []

    def _next_id(self) -> str:
        self.counter += 1
        return f"*{self.counter:X}"

    def add(self, **fields) -> list[dict]:
        self.add_calls.append(fields)
        new_id = self._next_id()
        entry = {".id": new_id, **{k: str(v) for k, v in fields.items()}}
        self.store[new_id] = entry
        return [entry]

    def get(self, **filters) -> list[dict]:
        results = []
        for entry in self.store.values():
            if all(entry.get(k) == str(v) for k, v in filters.items()):
                results.append(entry)
        return results

    def set(self, id: str, **fields) -> None:
        self.set_calls.append({"id": id, **fields})
        if id in self.store:
            self.store[id].update({k: str(v) for k, v in fields.items()})

    def remove(self, id: str) -> None:
        self.removed_ids.append(id)
        self.store.pop(id, None)

    def call(self, command: str, args: dict) -> None:
        self.calls.append((command, args))


class FakeApi:
    """Routes resource paths to FakeResource instances."""

    def __init__(self):
        self.resources: dict[str, FakeResource] = {}

    def get_resource(self, path: str) -> FakeResource:
        if path not in self.resources:
            self.resources[path] = FakeResource(path)
        return self.resources[path]


class FakeClient(UserManagerClient):
    """UserManagerClient subclass that skips the real connection."""

    def __init__(self):
        super().__init__(host="fake", username="u", password="p", port=8728)
        self.api = FakeApi()

    @classmethod
    def _fake(cls):
        return cls()

    # Bypass the real RouterOS pool: run directly against the fake api.
    def _run(self, fn):
        return fn(self.api)


@pytest.fixture()
def client():
    return FakeClient()


def _run_in_fake(client: FakeClient, fn):
    return fn(client.api)


def _make_contextmanager(client: FakeClient):
    from contextlib import contextmanager

    @contextmanager
    def _cm():
        yield client.api

    return _cm()


def test_gb_to_bytes():
    assert UserManagerClient._gb_to_bytes(1) == 1024 ** 3
    assert UserManagerClient._gb_to_bytes(1.5) == int(1.5 * 1024 ** 3)


def test_naming_conventions():
    assert UserManagerClient._profile_name("alice") == "pf_alice"
    assert UserManagerClient._limitation_name("alice") == "lim_alice"
    assert UserManagerClient._schedule_name("alice") == "disable-alice"


def test_create_user_idempotent(client, monkeypatch):
    monkeypatch.setattr(client, "_connect", lambda: _make_contextmanager(client))

    first_id = client.create_user("alice", "secret")
    second_id = client.create_user("alice", "secret")

    assert first_id == second_id  # second call returns existing id
    users = client.api.get_resource("/user-manager/user").get(name="alice")
    assert len(users) == 1


def test_set_user_data_limit_provisions_profile_and_limitation(client, monkeypatch):
    monkeypatch.setattr(client, "_connect", lambda: _make_contextmanager(client))

    client.create_user("alice", "secret")
    limit_bytes = client.set_user_data_limit("alice", 2)

    assert limit_bytes == 2 * 1024 ** 3

    profile = client.api.get_resource("/user-manager/profile").get(name="pf_alice")
    limitation = client.api.get_resource("/user-manager/limitation").get(name="lim_alice")
    pl = client.api.get_resource("/user-manager/profile-limitation").get()
    up = client.api.get_resource("/user-manager/user-profile").get()

    assert profile and profile[0]["name"] == "pf_alice"
    assert profile[0]["validity"] == "unlimited"
    assert limitation and limitation[0]["transfer-limit"] == str(2 * 1024 ** 3)
    assert pl, "profile-limitation link should be created"
    assert up, "user-profile assignment should be created"


def test_update_user_data_limit_accumulate(client, monkeypatch):
    monkeypatch.setattr(client, "_connect", lambda: _make_contextmanager(client))

    client.create_user("alice", "secret")
    client.set_user_data_limit("alice", 5)

    new_limit = client.update_user_data_limit("alice", 3, accumulate=True)
    assert new_limit == 8 * 1024 ** 3

    limitation = client.api.get_resource("/user-manager/limitation").get(name="lim_alice")
    assert limitation[0]["transfer-limit"] == str(8 * 1024 ** 3)


def test_clear_user_quota_removes_limitation(client, monkeypatch):
    monkeypatch.setattr(client, "_connect", lambda: _make_contextmanager(client))

    client.create_user("alice", "secret")
    client.set_user_data_limit("alice", 5)
    assert client.api.get_resource("/user-manager/limitation").get(name="lim_alice")

    client.clear_user_quota("alice")
    assert not client.api.get_resource("/user-manager/limitation").get(name="lim_alice")


def test_schedule_user_disable_creates_then_removes_scheduler(client, monkeypatch):
    monkeypatch.setattr(client, "_connect", lambda: _make_contextmanager(client))

    run_at = datetime.utcnow() + timedelta(days=2)
    client.schedule_user_disable("alice", run_at)

    scheduler = client.api.get_resource("/system/scheduler")
    entries = scheduler.get(name="disable-alice")
    assert entries
    assert "user-manager/user set" in entries[0]["on_event"]
    assert "user-manager/session remove" in entries[0]["on_event"]

    # Removing the schedule.
    client.schedule_user_disable("alice", None)
    assert not scheduler.get(name="disable-alice")


def test_disable_user_sets_disabled_and_terminates_session(client, monkeypatch):
    monkeypatch.setattr(client, "_connect", lambda: _make_contextmanager(client))

    client.create_user("alice", "secret")
    user_resource = client.api.get_resource("/user-manager/user")
    alice_id = user_resource.get(name="alice")[0][".id"]

    # Simulate an active session.
    sessions = client.api.get_resource("/user-manager/session")
    sessions.add(user="alice", active="true", uptime="00:10:00", bytes_in="100", bytes_out="200")

    client.disable_user("alice")

    assert user_resource.get(name="alice")[0]["disabled"] == "yes"
    assert not sessions.get(user="alice")


def test_remove_user_tears_down_everything(client, monkeypatch):
    monkeypatch.setattr(client, "_connect", lambda: _make_contextmanager(client))

    client.create_user("alice", "secret")
    client.set_user_data_limit("alice", 5)
    client.schedule_user_disable("alice", datetime.utcnow() + timedelta(days=1))

    client.remove_user("alice")

    assert not client.api.get_resource("/user-manager/user").get(name="alice")
    assert not client.api.get_resource("/user-manager/profile").get(name="pf_alice")
    assert not client.api.get_resource("/user-manager/limitation").get(name="lim_alice")
    assert not client.api.get_resource("/system/scheduler").get(name="disable-alice")


def test_get_user_usage_aggregates_sessions(client, monkeypatch):
    monkeypatch.setattr(client, "_connect", lambda: _make_contextmanager(client))

    client.create_user("alice", "secret")
    client.set_user_data_limit("alice", 1)  # 1 GB cap

    sessions = client.api.get_resource("/user-manager/session")
    sessions.add(user="alice", active="true", **{"bytes-in": "200", "bytes-out": "100"})
    sessions.add(user="alice", active="false", **{"bytes-in": "400", "bytes-out": "300"})

    usage = client.get_user_usage("alice")
    assert usage["limit_bytes"] == 1024 ** 3
    assert usage["consumed_bytes"] == 1000
    assert usage["remaining_bytes"] == 1024 ** 3 - 1000
