"""MikroTik RouterOS v7 User Manager client.

The client follows the *service catalog* model described in the project
specification:

* Profiles and limitations are defined **once** per internet package and are
  reused for every user (no more ``pf_<username>`` / ``lim_<username>`` objects
  created per purchase).
* Charging a user simply assigns the package profile to the User Manager user.

All calls are wrapped with a small retry helper because RouterOS API
connections regularly fail transiently.
"""

from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, TypeVar
from zoneinfo import ZoneInfo

from routeros_api import RouterOsApiPool
from routeros_api import sentence as _ros_sentence

logger = logging.getLogger(__name__)

# RouterOS 7's User Manager returns a `!empty` reply word for empty query
# results (e.g. /user-manager/session with no matches). The `routeros-api`
# library (0.18.x) only knows !re/!trap/!fatal/!done and raises a parsing
# error on !empty. We extend its regex once at import time so empty results
# are returned as an empty list instead of crashing.
if not _ros_sentence.response_re.match(b"!empty"):
    import re

    _ros_sentence.response_re = re.compile(rb"^!(re|trap|fatal|done|empty)$")


T = TypeVar("T")


class MikrotikError(RuntimeError):
    """Raised when an operation against a MikroTik device fails."""


def retry(
    func: Callable[[], T],
    *,
    attempts: int = 3,
    base_delay: float = 0.5,
    action: str = "mikrotik-call",
) -> T:
    """Run ``func`` with exponential backoff. Re-raises as :class:`MikrotikError`."""
    last_exc: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return func()
        except Exception as exc:  # noqa: BLE001 - routeros-api raises broad errors
            last_exc = exc
            logger.warning(
                "%s failed (attempt %s/%s): %s", action, attempt, attempts, exc
            )
            if attempt < attempts:
                time.sleep(base_delay * (2 ** (attempt - 1)))
    raise MikrotikError(f"{action} failed after {attempts} attempts: {last_exc}")


class UserManagerClient:
    """Client for MikroTik RouterOS v7 User Manager (AAA)."""

    def __init__(
        self,
        host: str,
        username: str,
        password: str,
        port: int = 8728,
        use_ssl: bool = False,
    ) -> None:
        self.host = host
        self.username = username
        self.password = password
        self.port = port
        self.use_ssl = use_ssl

    # ------------------------------------------------------------------ #
    # Connection
    # ------------------------------------------------------------------ #
    @contextmanager
    def _connect(self):
        pool = RouterOsApiPool(
            host=self.host,
            username=self.username,
            password=self.password,
            port=self.port,
            use_ssl=self.use_ssl,
            plaintext_login=True,
        )
        try:
            yield pool.get_api()
        finally:
            try:
                pool.disconnect()
            except Exception:  # noqa: BLE001
                pass

    def _run(self, action: str, fn: Callable[[Any], T]) -> T:
        """Open a connection and run ``fn(api)`` with retries."""

        def _call() -> T:
            with self._connect() as api:
                return fn(api)

        return retry(_call, action=action)

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def gb_to_bytes(gb: float) -> int:
        return int(float(gb) * (1024**3))

    @staticmethod
    def _resolve_id(entry: dict[str, str]) -> str | None:
        return entry.get(".id") or entry.get("id")

    @staticmethod
    def _as_bool(value: Any) -> bool:
        return value in ("true", "yes", "1", True)

    @staticmethod
    def _first(entries: Iterable[dict[str, str]]) -> dict[str, str] | None:
        for entry in entries:
            return entry
        return None

    # Resources ---------------------------------------------------------- #
    def _users(self, api):
        return api.get_resource("/user-manager/user")

    def _profiles(self, api):
        return api.get_resource("/user-manager/profile")

    def _limitations(self, api):
        return api.get_resource("/user-manager/limitation")

    def _profile_limitations(self, api):
        return api.get_resource("/user-manager/profile-limitation")

    def _user_profiles(self, api):
        return api.get_resource("/user-manager/user-profile")

    def _sessions(self, api):
        return api.get_resource("/user-manager/session")

    def _schedulers(self, api):
        return api.get_resource("/system/scheduler")

    def _user_entry(self, api, username: str) -> tuple[Any, dict[str, str], str]:
        resource = self._users(api)
        found = resource.get(name=username)
        if not found:
            raise MikrotikError(f"User Manager user '{username}' not found")
        entry = found[0]
        user_id = self._resolve_id(entry)
        if not user_id:
            raise MikrotikError("RouterOS response is missing the user identifier")
        return resource, entry, user_id

    # ------------------------------------------------------------------ #
    # Health
    # ------------------------------------------------------------------ #
    def check_health(self) -> dict[str, Any]:
        def _fn(api) -> dict[str, Any]:
            identity = api.get_resource("/system/identity").get()
            resource = api.get_resource("/system/resource").get()

            user_manager_available = True
            try:
                self._users(api).get()
            except Exception:  # noqa: BLE001
                user_manager_available = False

            return {
                "status": "healthy",
                "identity": identity[0].get("name") if identity else None,
                "uptime": resource[0].get("uptime") if resource else None,
                "version": resource[0].get("version") if resource else None,
                "user_manager": "available"
                if user_manager_available
                else "unavailable",
            }

        return self._run("check-health", _fn)

    # ------------------------------------------------------------------ #
    # Package catalog (profile + limitation)
    # ------------------------------------------------------------------ #
    def ensure_package(
        self,
        *,
        profile_name: str,
        limitation_name: str | None = None,
        data_limit_bytes: int | None = None,
        validity_days: int | None = None,
        rate_limit: str | None = None,
    ) -> dict[str, Any]:
        """Create or update the profile/limitation pair backing a package.

        This is an administrative operation and is called when a package is
        defined or edited, never per user purchase.
        """

        def _fn(api) -> dict[str, Any]:
            profile_id = self._ensure_profile(api, profile_name, validity_days)

            limitation_id = None
            if limitation_name and (data_limit_bytes or rate_limit):
                limitation_id = self._ensure_limitation(
                    api,
                    limitation_name,
                    data_limit_bytes=data_limit_bytes,
                    rate_limit=rate_limit,
                )
                self._link_profile_limitation(api, profile_name, limitation_name)

            return {
                "profile_name": profile_name,
                "profile_id": profile_id,
                "limitation_name": limitation_name if limitation_id else None,
                "limitation_id": limitation_id,
            }

        return self._run(f"ensure-package:{profile_name}", _fn)

    def _ensure_profile(
        self, api, profile_name: str, validity_days: int | None
    ) -> str | None:
        resource = self._profiles(api)
        validity = f"{int(validity_days)}d" if validity_days else "unlimited"

        existing = resource.get(name=profile_name)
        if existing:
            profile_id = self._resolve_id(existing[0])
            resource.set(id=profile_id, validity=validity)
            return profile_id

        resource.add(name=profile_name, validity=validity)
        created = resource.get(name=profile_name)
        return self._resolve_id(created[0]) if created else None

    def _ensure_limitation(
        self,
        api,
        limitation_name: str,
        *,
        data_limit_bytes: int | None,
        rate_limit: str | None,
    ) -> str | None:
        resource = self._limitations(api)
        params: dict[str, str] = {}
        if data_limit_bytes:
            params["transfer-limit"] = str(int(data_limit_bytes))
        if rate_limit:
            # User Manager v7 exposes separate receive/transmit fields rather
            # than a single `rate-limit` property. The public API accepts the
            # familiar `download/upload` form (for example, `10M/2M`).
            rx_limit, separator, tx_limit = rate_limit.partition("/")
            rx_limit = rx_limit.strip()
            tx_limit = tx_limit.strip() if separator else rx_limit
            if not rx_limit or not tx_limit:
                raise MikrotikError(
                    "Rate limit must use 'download/upload', for example '10M/2M'"
                )
            params["rate-limit-rx"] = rx_limit
            params["rate-limit-tx"] = tx_limit

        existing = resource.get(name=limitation_name)
        if existing:
            limitation_id = self._resolve_id(existing[0])
            if params:
                resource.set(id=limitation_id, **params)
            return limitation_id

        resource.add(name=limitation_name, **params)
        created = resource.get(name=limitation_name)
        return self._resolve_id(created[0]) if created else None

    def _link_profile_limitation(
        self, api, profile_name: str, limitation_name: str
    ) -> None:
        resource = self._profile_limitations(api)
        existing = resource.get(profile=profile_name, limitation=limitation_name)
        if existing:
            return
        resource.add(profile=profile_name, limitation=limitation_name)

    def list_profiles(self) -> list[dict[str, Any]]:
        return self._run("list-profiles", lambda api: list(self._profiles(api).get()))

    def list_limitations(self) -> list[dict[str, Any]]:
        return self._run(
            "list-limitations", lambda api: list(self._limitations(api).get())
        )

    def remove_package(self, profile_name: str, limitation_name: str | None) -> None:
        """Remove a package's profile/limitation objects from the device."""

        def _fn(api) -> None:
            pl_resource = self._profile_limitations(api)
            for link in pl_resource.get(profile=profile_name):
                link_id = self._resolve_id(link)
                if link_id:
                    pl_resource.remove(id=link_id)

            up_resource = self._user_profiles(api)
            for assignment in up_resource.get(profile=profile_name):
                assignment_id = self._resolve_id(assignment)
                if assignment_id:
                    up_resource.remove(id=assignment_id)

            if limitation_name:
                limitation_resource = self._limitations(api)
                for limitation in limitation_resource.get(name=limitation_name):
                    limitation_id = self._resolve_id(limitation)
                    if limitation_id:
                        limitation_resource.remove(id=limitation_id)

            profile_resource = self._profiles(api)
            for profile in profile_resource.get(name=profile_name):
                profile_id = self._resolve_id(profile)
                if profile_id:
                    profile_resource.remove(id=profile_id)

        self._run(f"remove-package:{profile_name}", _fn)

    # ------------------------------------------------------------------ #
    # User lifecycle
    # ------------------------------------------------------------------ #
    def user_exists(self, username: str) -> bool:
        return self._run(
            f"user-exists:{username}",
            lambda api: bool(self._users(api).get(name=username)),
        )

    def ensure_user(
        self,
        username: str,
        password: str = "",
        shared_users: int | None = None,
    ) -> str | None:
        """Create the User Manager user when missing. Returns its identifier."""

        def _fn(api) -> str | None:
            resource = self._users(api)
            existing = resource.get(name=username)
            if existing:
                return self._resolve_id(existing[0])

            params: dict[str, str] = {"name": username, "password": password or ""}
            if shared_users is not None:
                params["shared-users"] = str(int(shared_users))
            resource.add(**params)

            created = resource.get(name=username)
            if not created:
                raise MikrotikError(f"User {username} was created but cannot be read")
            return self._resolve_id(created[0])

        return self._run(f"ensure-user:{username}", _fn)

    def update_user_password(self, username: str, password: str) -> None:
        def _fn(api) -> None:
            resource, _, user_id = self._user_entry(api, username)
            resource.set(id=user_id, password=password)

        self._run(f"update-password:{username}", _fn)

    def set_shared_users(self, username: str, shared_users: int | None) -> None:
        def _fn(api) -> None:
            resource, _, user_id = self._user_entry(api, username)
            value = str(int(shared_users)) if shared_users is not None else "1"
            resource.set(id=user_id, **{"shared-users": value})

        self._run(f"set-shared-users:{username}", _fn)

    def enable_user(self, username: str) -> None:
        def _fn(api) -> None:
            resource, _, user_id = self._user_entry(api, username)
            resource.set(id=user_id, disabled="no")

        self._run(f"enable-user:{username}", _fn)

    def disable_user(self, username: str) -> None:
        def _fn(api) -> None:
            resource, _, user_id = self._user_entry(api, username)
            resource.set(id=user_id, disabled="yes")
            self._terminate_sessions(api, username)

        self._run(f"disable-user:{username}", _fn)

    def reset_usage(self, username: str) -> None:
        def _fn(api) -> None:
            resource, _, user_id = self._user_entry(api, username)
            try:
                resource.call("reset-counters", {"numbers": user_id})
            except Exception:  # noqa: BLE001 - not available on every ROS build
                logger.warning("reset-counters unsupported for %s", username)
            resource.set(id=user_id, disabled="no")

        self._run(f"reset-usage:{username}", _fn)

    def schedule_user_disable(self, username: str, valid_until: datetime | None) -> None:
        """Disable a user and terminate sessions at an absolute expiry time.

        User Manager's ``user-profile.end-time`` is read-only. This scheduler
        preserves the expiry stored by a successful charge when a deleted user
        or profile assignment is restored.
        """
        scheduler_name = f"um-expire-{username}"

        def _fn(api) -> None:
            scheduler = self._schedulers(api)
            existing = scheduler.get(name=scheduler_name)
            if valid_until is None:
                for entry in existing:
                    entry_id = self._resolve_id(entry)
                    if entry_id:
                        scheduler.remove(id=entry_id)
                return

            run_at = valid_until
            try:
                clock = api.get_resource("/system/clock").get()
                timezone_name = clock[0].get("time-zone-name") if clock else None
                if timezone_name:
                    run_at = valid_until.replace(tzinfo=timezone.utc).astimezone(
                        ZoneInfo(str(timezone_name))
                    ).replace(tzinfo=None)
            except Exception as exc:  # noqa: BLE001 - scheduler can use UTC as fallback
                logger.warning(
                    "Could not determine MikroTik timezone for %s; using UTC: %s",
                    username,
                    exc,
                )

            escaped_username = username.replace("\\", "\\\\").replace('"', '\\"')
            escaped_scheduler_name = scheduler_name.replace("\\", "\\\\").replace(
                '"', '\\"'
            )
            on_event = (
                f'/user-manager/user set [find name="{escaped_username}"] disabled=yes; '
                f'/user-manager/session remove [find user="{escaped_username}"]; '
                f'/system scheduler remove [find name="{escaped_scheduler_name}"]'
            )
            schedule = {
                "start-date": run_at.strftime("%b/%d/%Y").lower(),
                "start-time": run_at.strftime("%H:%M:%S"),
                "interval": "00:00:00",
                "on-event": on_event,
            }
            if existing:
                entry_id = self._resolve_id(existing[0])
                if entry_id:
                    scheduler.set(id=entry_id, **schedule)
                    return
            scheduler.add(name=scheduler_name, **schedule)

        self._run(f"schedule-user-disable:{username}", _fn)

    def remove_user(self, username: str) -> None:
        """Remove the user and its profile assignments (packages are untouched)."""

        def _fn(api) -> None:
            up_resource = self._user_profiles(api)
            for assignment in up_resource.get(user=username):
                assignment_id = self._resolve_id(assignment)
                if assignment_id:
                    up_resource.remove(id=assignment_id)

            resource = self._users(api)
            for entry in resource.get(name=username):
                user_id = self._resolve_id(entry)
                if user_id:
                    resource.remove(id=user_id)

        self._run(f"remove-user:{username}", _fn)

    # ------------------------------------------------------------------ #
    # Charging (assign a catalog package to a user)
    # ------------------------------------------------------------------ #
    def assign_package(
        self,
        *,
        username: str,
        password: str = "",
        profile_name: str,
        shared_users: int | None = None,
        replace_existing: bool = True,
    ) -> dict[str, Any]:
        """Apply an internet package to a user by assigning its profile.

        The operation is idempotent: assigning the same profile twice does not
        create a duplicate ``user-profile`` entry.
        """

        def _fn(api) -> dict[str, Any]:
            profiles = self._profiles(api).get(name=profile_name)
            if not profiles:
                raise MikrotikError(
                    f"Profile '{profile_name}' does not exist on the device; "
                    "define the package first"
                )

            user_resource = self._users(api)
            existing_user = user_resource.get(name=username)
            if not existing_user:
                params: dict[str, str] = {"name": username, "password": password or ""}
                if shared_users is not None:
                    params["shared-users"] = str(int(shared_users))
                user_resource.add(**params)
                existing_user = user_resource.get(name=username)
            elif shared_users is not None:
                user_resource.set(
                    id=self._resolve_id(existing_user[0]),
                    **{"shared-users": str(int(shared_users))},
                )

            user_id = self._resolve_id(existing_user[0]) if existing_user else None

            up_resource = self._user_profiles(api)
            assignments = up_resource.get(user=username)
            already_assigned = False
            for assignment in assignments:
                if assignment.get("profile") == profile_name:
                    already_assigned = True
                    continue
                if replace_existing:
                    assignment_id = self._resolve_id(assignment)
                    if assignment_id:
                        up_resource.remove(id=assignment_id)

            if not already_assigned:
                up_resource.add(user=username, profile=profile_name)

            # Make sure the user is active after a successful charge.
            if user_id:
                user_resource.set(id=user_id, disabled="no")

            return {
                "username": username,
                "um_user_id": user_id,
                "profile": profile_name,
                "already_assigned": already_assigned,
            }

        return self._run(f"assign-package:{username}", _fn)

    # ------------------------------------------------------------------ #
    # State / usage
    # ------------------------------------------------------------------ #
    def get_user_profiles(self, username: str) -> list[dict[str, Any]]:
        return self._run(
            f"user-profiles:{username}",
            lambda api: list(self._user_profiles(api).get(user=username)),
        )

    def get_profile_limit_bytes(self, profile_name: str) -> int | None:
        """Total transfer limit (bytes) of the limitations linked to a profile."""

        def _fn(api) -> int | None:
            links = self._profile_limitations(api).get(profile=profile_name)
            if not links:
                return None
            total = 0
            found = False
            limitation_resource = self._limitations(api)
            for link in links:
                name = link.get("limitation")
                if not name:
                    continue
                for limitation in limitation_resource.get(name=name):
                    transfer = limitation.get("transfer-limit")
                    if transfer:
                        try:
                            total += int(transfer)
                            found = True
                        except (TypeError, ValueError):
                            continue
            return total if found else None

        return self._run(f"profile-limit:{profile_name}", _fn)

    def list_sessions(self, username: str, active_only: bool = False) -> list[dict]:
        def _fn(api) -> list[dict]:
            result: list[dict] = []
            for s in self._sessions(api).get(user=username):
                is_active = self._as_bool(s.get("active"))
                if active_only and not is_active:
                    continue
                result.append(
                    {
                        "id": self._resolve_id(s),
                        "user": s.get("user"),
                        "address": s.get("address"),
                        "nas": s.get("nas"),
                        "started": s.get("started") or s.get("from-time"),
                        "ended": s.get("ended") or s.get("till-time"),
                        "active": is_active,
                        "uptime": s.get("uptime"),
                        "bytes_in": s.get("bytes-in") or s.get("recv"),
                        "bytes_out": s.get("bytes-out") or s.get("sent"),
                        "download": s.get("download"),
                        "upload": s.get("upload"),
                    }
                )
            return result

        return self._run(f"list-sessions:{username}", _fn)

    def terminate_sessions(self, username: str) -> int:
        return self._run(
            f"terminate-sessions:{username}",
            lambda api: self._terminate_sessions(api, username),
        )

    def _terminate_sessions(self, api, username: str) -> int:
        resource = self._sessions(api)
        count = 0
        for s in resource.get(user=username):
            if not self._as_bool(s.get("active")):
                continue
            sid = self._resolve_id(s)
            if sid:
                resource.remove(id=sid)
                count += 1
        return count

    def get_user_state(self, username: str) -> dict[str, Any]:
        """Return the full device-side state of a user.

        Includes the assigned profile, quota, consumption and remaining bytes.
        This is the single source of truth used to detect conflicts with the
        local database.
        """

        def _fn(api) -> dict[str, Any]:
            users = self._users(api).get(name=username)
            if not users:
                return {
                    "username": username,
                    "exists": False,
                    "disabled": None,
                    "profile": None,
                    "limit_bytes": None,
                    "consumed_bytes": 0,
                    "remaining_bytes": None,
                    "active_sessions": 0,
                }

            user = users[0]
            assignments = self._user_profiles(api).get(user=username)
            profile_name = assignments[0].get("profile") if assignments else None
            end_time = assignments[0].get("end-time") if assignments else None

            limit_bytes = None
            if profile_name:
                links = self._profile_limitations(api).get(profile=profile_name)
                limitation_resource = self._limitations(api)
                total = 0
                found = False
                for link in links:
                    name = link.get("limitation")
                    if not name:
                        continue
                    for limitation in limitation_resource.get(name=name):
                        transfer = limitation.get("transfer-limit")
                        if transfer:
                            try:
                                total += int(transfer)
                                found = True
                            except (TypeError, ValueError):
                                continue
                limit_bytes = total if found else None

            consumed = 0
            active_sessions = 0
            for s in self._sessions(api).get(user=username):
                if self._as_bool(s.get("active")):
                    active_sessions += 1
                for key in ("bytes-in", "bytes-out", "download", "upload"):
                    value = s.get(key)
                    if value:
                        try:
                            consumed += int(value)
                        except (TypeError, ValueError):
                            continue

            remaining = (limit_bytes - consumed) if limit_bytes else None
            return {
                "username": username,
                "exists": True,
                "disabled": self._as_bool(user.get("disabled")),
                "profile": profile_name,
                "end_time": end_time,
                "limit_bytes": limit_bytes,
                "consumed_bytes": consumed,
                "remaining_bytes": remaining,
                "active_sessions": active_sessions,
            }

        return self._run(f"user-state:{username}", _fn)

    def get_user_usage(self, username: str) -> dict[str, Any]:
        state = self.get_user_state(username)
        return {
            "username": username,
            "limit_bytes": state.get("limit_bytes"),
            "consumed_bytes": state.get("consumed_bytes", 0),
            "remaining_bytes": state.get("remaining_bytes"),
        }

    def list_users(self) -> list[dict[str, Any]]:
        return self._run("list-users", lambda api: list(self._users(api).get()))
