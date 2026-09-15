from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.database import Base
from app.models.models import Router, User, UserRouterAccess
from app.services import access_service


class DummyUserManagerClient:
    """In-memory stand-in for UserManagerClient used by the service tests.

    Mirrors the public method surface of app.services.mikrotik_client.UserManagerClient
    so access_service can be exercised without a real router.
    """

    def __init__(self):
        self.created_users: list[tuple[str, str]] = []
        self.existing_users: set[str] = set()
        self.set_user_data_limit_calls: list[tuple[str, float]] = []
        self.update_user_data_limit_calls: list[tuple[str, float, bool]] = []
        self.clear_user_quota_calls: list[str] = []
        self.set_user_validity_calls: list[tuple[str, int | None]] = []
        self.removed_users: list[str] = []
        self.disabled_users: list[str] = []
        self.data_limits: dict[str, int] = {}

    # --- user lifecycle ---
    def user_exists(self, username: str) -> bool:
        return username in self.existing_users

    def create_user(
        self, *, username: str, password: str, shared_secret: str | None = None
    ) -> str:
        self.created_users.append((username, password))
        self.existing_users.add(username)
        return f"id-{username}"

    def remove_user(self, name: str) -> None:
        self.removed_users.append(name)
        self.existing_users.discard(name)

    def disable_user(self, username: str) -> None:
        self.disabled_users.append(username)

    # --- data limit ---
    def set_user_data_limit(self, username: str, data_limit_gb: float) -> int:
        self.set_user_data_limit_calls.append((username, data_limit_gb))
        limit_bytes = int(float(data_limit_gb) * (1024**3))
        self.data_limits[username] = limit_bytes
        return limit_bytes

    def update_user_data_limit(
        self, *, username: str, data_limit_gb: float, accumulate: bool
    ) -> int:
        self.update_user_data_limit_calls.append((username, data_limit_gb, accumulate))
        limit_bytes = int(float(data_limit_gb) * (1024**3))
        if accumulate:
            limit_bytes += self.data_limits.get(username, 0)
        self.data_limits[username] = limit_bytes
        return limit_bytes

    def clear_user_quota(self, username: str) -> None:
        self.clear_user_quota_calls.append(username)
        self.data_limits.pop(username, None)

    # --- profile validity ---
    def set_user_validity(self, username: str, valid_days: int | None) -> None:
        self.set_user_validity_calls.append((username, valid_days))


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def assert_datetime_close(
    actual: datetime, expected: datetime, tolerance: timedelta = timedelta(seconds=5)
):
    assert abs(actual - expected) <= tolerance, f"{actual=}, {expected=}, {tolerance=}"


def test_create_access_provisions_um_user_with_data_and_date_limits(
    db_session, monkeypatch
):
    router = Router(
        name="router-1", host="10.0.0.1", port=8728, username="admin", password="pw"
    )
    users = [
        User(username="user1", password="pw1"),
        User(username="user2", password="pw2"),
        User(username="user3", password="pw3"),
    ]
    db_session.add(router)
    db_session.add_all(users)
    db_session.commit()

    client = DummyUserManagerClient()
    monkeypatch.setattr(access_service, "get_router_client", lambda _: client)

    # user1: data limit only
    access1 = access_service.create_access(
        db=db_session,
        user_id=users[0].id,
        router_id=router.id,
        data_limit_gb=5,
        valid_days=None,
    )
    # user2: date limit only
    access2 = access_service.create_access(
        db=db_session,
        user_id=users[1].id,
        router_id=router.id,
        data_limit_gb=None,
        valid_days=3,
    )
    # user3: both
    access3 = access_service.create_access(
        db=db_session,
        user_id=users[2].id,
        router_id=router.id,
        data_limit_gb=2,
        valid_days=4,
    )

    # Users were created on the router (UM user provisioning).
    assert ("user1", "pw1") in client.created_users
    assert ("user2", "pw2") in client.created_users
    assert ("user3", "pw3") in client.created_users

    # Data limits applied via UM limitation transfer cap.
    assert ("user1", 5) in client.set_user_data_limit_calls
    assert ("user3", 2) in client.set_user_data_limit_calls
    assert not any(u == "user2" for u, _ in client.set_user_data_limit_calls)

    # Date limits applied via profile validity (also mirrored in DB valid_until).
    record1 = db_session.get(UserRouterAccess, access1.id)
    record2 = db_session.get(UserRouterAccess, access2.id)
    record3 = db_session.get(UserRouterAccess, access3.id)

    assert record1.data_limit_gb == 5
    assert record1.valid_until is None

    assert record2.data_limit_gb is None
    assert record2.valid_until is not None
    assert_datetime_close(record2.valid_until, datetime.utcnow() + timedelta(days=3))

    assert record3.data_limit_gb == 2
    assert record3.valid_until is not None
    assert_datetime_close(record3.valid_until, datetime.utcnow() + timedelta(days=4))

    assert ("user2", 3) in client.set_user_validity_calls
    assert ("user3", 4) in client.set_user_validity_calls


def test_update_access_changes_data_limit_and_validity(db_session, monkeypatch):
    router = Router(
        name="router-1", host="10.0.0.1", port=8728, username="admin", password="pw"
    )
    user = User(username="user1", password="pw1")
    db_session.add(router)
    db_session.add(user)
    db_session.commit()

    client = DummyUserManagerClient()
    monkeypatch.setattr(access_service, "get_router_client", lambda _: client)

    access = access_service.create_access(
        db=db_session,
        user_id=user.id,
        router_id=router.id,
        data_limit_gb=5,
        valid_days=4,
    )

    # Update data limit.
    updated = access_service.update_access(db_session, access.id, {"data_limit_gb": 9})
    record = db_session.get(UserRouterAccess, updated.id)
    assert record.data_limit_gb == 9
    assert ("user1", 9) in client.set_user_data_limit_calls

    # Clear the data limit.
    updated = access_service.update_access(
        db_session, access.id, {"data_limit_gb": None}
    )
    record = db_session.get(UserRouterAccess, updated.id)
    assert record.data_limit_gb is None
    assert "user1" in client.clear_user_quota_calls

    # Extend validity.
    updated = access_service.update_access(db_session, access.id, {"valid_days": 7})
    record = db_session.get(UserRouterAccess, updated.id)
    assert_datetime_close(record.valid_until, datetime.utcnow() + timedelta(days=7))

    # Remove expiry.
    updated = access_service.update_access(db_session, access.id, {"valid_days": None})
    record = db_session.get(UserRouterAccess, updated.id)
    assert record.valid_until is None


def test_extend_access_accumulates_quota_and_reschedules(db_session, monkeypatch):
    router = Router(
        name="router-1", host="10.0.0.1", port=8728, username="admin", password="pw"
    )
    user = User(username="user1", password="pw1")
    db_session.add(router)
    db_session.add(user)
    db_session.commit()

    client = DummyUserManagerClient()
    monkeypatch.setattr(access_service, "get_router_client", lambda _: client)

    access = access_service.create_access(
        db=db_session,
        user_id=user.id,
        router_id=router.id,
        data_limit_gb=5,
        valid_days=4,
    )

    extended = access_service.extend_access(
        db_session, access.id, data_limit_gb=3, valid_days=2
    )
    record = db_session.get(UserRouterAccess, extended.id)

    # The extend must accumulate, not replace.
    assert ("user1", 3, True) in client.update_user_data_limit_calls
    assert record.data_limit_gb is not None and record.data_limit_gb >= 8
    assert_datetime_close(record.valid_until, datetime.utcnow() + timedelta(days=2))


def test_extend_access_requires_a_change(db_session, monkeypatch):
    router = Router(
        name="router-1", host="10.0.0.1", port=8728, username="admin", password="pw"
    )
    user = User(username="user1", password="pw1")
    db_session.add(router)
    db_session.add(user)
    db_session.commit()

    client = DummyUserManagerClient()
    monkeypatch.setattr(access_service, "get_router_client", lambda _: client)

    access = access_service.create_access(
        db=db_session,
        user_id=user.id,
        router_id=router.id,
        data_limit_gb=5,
        valid_days=4,
    )

    import fastapi

    with pytest.raises(fastapi.HTTPException) as exc:
        access_service.extend_access(db_session, access.id)
    assert exc.value.status_code == 400


def test_delete_access_removes_user_when_no_other_accesses(db_session, monkeypatch):
    router = Router(
        name="router-1", host="10.0.0.1", port=8728, username="admin", password="pw"
    )
    user = User(username="user1", password="pw1")
    db_session.add(router)
    db_session.add(user)
    db_session.commit()

    client = DummyUserManagerClient()
    monkeypatch.setattr(access_service, "get_router_client", lambda _: client)

    access = access_service.create_access(
        db=db_session,
        user_id=user.id,
        router_id=router.id,
        data_limit_gb=5,
        valid_days=4,
    )

    access_service.delete_access(db_session, access.id)

    assert "user1" in client.removed_users
    assert db_session.get(UserRouterAccess, access.id) is None


def test_delete_access_keeps_user_when_other_accesses_remain(db_session, monkeypatch):
    # The (user_id, router_id) pair is unique, so use two distinct routers
    # to give the user a second active access on a different router.
    router1 = Router(
        name="router-1", host="10.0.0.1", port=8728, username="admin", password="pw"
    )
    router2 = Router(
        name="router-2", host="10.0.0.2", port=8728, username="admin", password="pw"
    )
    user = User(username="user1", password="pw1")
    db_session.add(router1)
    db_session.add(router2)
    db_session.add(user)
    db_session.commit()

    client = DummyUserManagerClient()
    monkeypatch.setattr(access_service, "get_router_client", lambda _: client)

    first = access_service.create_access(
        db=db_session,
        user_id=user.id,
        router_id=router1.id,
        data_limit_gb=5,
        valid_days=30,
    )
    second = access_service.create_access(
        db=db_session,
        user_id=user.id,
        router_id=router2.id,
        data_limit_gb=10,
        valid_days=60,
    )

    access_service.delete_access(db_session, first.id)

    # User must NOT be removed because another access remains on router2.
    assert "user1" not in client.removed_users
    assert db_session.get(UserRouterAccess, first.id) is None
    assert db_session.get(UserRouterAccess, second.id) is not None
