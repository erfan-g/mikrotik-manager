from contextlib import contextmanager
from datetime import datetime

from routeros_api import RouterOsApiPool
from routeros_api import sentence as _ros_sentence

# RouterOS 7's User Manager returns a `!empty` reply word for empty query
# results (e.g. /user-manager/session with no matches). The `routeros-api`
# library (0.18.x) only knows !re/!trap/!fatal/!done and raises a parsing
# error on !empty. We extend its regex once at import time so empty results
# are returned as an empty list instead of crashing. This is safe: !empty
# carries no attributes.
if not _ros_sentence.response_re.match(b"!empty"):
    import re

    _ros_sentence.response_re = re.compile(rb"^!(re|trap|fatal|done|empty)$")


class UserManagerClient:
    """Client for managing users via MikroTik RouterOS v7 User Manager (AAA).

    Per-user object naming convention (keeps objects isolated per access):
        profile:        pf_<username>
        limitation:     lim_<username>
        scheduler:      disable-<username>
    """

    def __init__(
        self,
        host: str,
        username: str,
        password: str,
        port: int = 8728,
        use_ssl: bool = False,
    ):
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
        """Context manager for API connection."""
        pool = RouterOsApiPool(
            host=self.host,
            username=self.username,
            password=self.password,
            port=self.port,
            use_ssl=self.use_ssl,
            plaintext_login=True,
        )
        try:
            api = pool.get_api()
            yield api
        finally:
            pool.disconnect()

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _gb_to_bytes(gb: float) -> int:
        """Convert gigabytes to bytes."""
        return int(float(gb) * (1024**3))

    @staticmethod
    def _resolve_id(entry: dict[str, str]) -> str | None:
        """Return MikroTik identifier from entry."""
        return entry.get(".id") or entry.get("id")

    @staticmethod
    def _profile_name(username: str) -> str:
        return f"pf_{username}"

    @staticmethod
    def _limitation_name(username: str) -> str:
        return f"lim_{username}"

    @staticmethod
    def _schedule_name(username: str) -> str:
        return f"disable-{username}"

    # ------------------------------------------------------------------ #
    # User Manager resource accessors
    # ------------------------------------------------------------------ #
    def _get_um_user(self, api):
        return api.get_resource("/user-manager/user")

    def _get_um_profile(self, api):
        return api.get_resource("/user-manager/profile")

    def _get_um_limitation(self, api):
        return api.get_resource("/user-manager/limitation")

    def _get_um_profile_limitation(self, api):
        return api.get_resource("/user-manager/profile-limitation")

    def _get_um_user_profile(self, api):
        return api.get_resource("/user-manager/user-profile")

    def _get_um_session(self, api):
        return api.get_resource("/user-manager/session")

    def _get_scheduler_resource(self, api):
        return api.get_resource("/system/scheduler")

    def _get_um_user_entry(self, api, username: str):
        """Return (user_resource, entry, user_id) for an existing UM user."""
        user_resource = self._get_um_user(api)
        # User Manager matches the username via the 'name' field.
        users = user_resource.get(name=username)
        if not users:
            raise ValueError(f"User Manager user {username} not found")

        entry = users[0]
        user_id = self._resolve_id(entry)
        if not user_id:
            raise ValueError("RouterOS response missing user identifier")

        return user_resource, entry, user_id

    # ------------------------------------------------------------------ #
    # Health
    # ------------------------------------------------------------------ #
    def check_health(self) -> dict[str, str | None]:
        """Check router connectivity and basic health information.

        Also reports whether the user-manager package is available.
        """
        with self._connect() as api:
            identity_resource = api.get_resource("/system/identity")
            resource_resource = api.get_resource("/system/resource")

            identity = identity_resource.get()
            resource = resource_resource.get()

            user_manager_available = True
            try:
                self._get_um_user(api).get()
            except Exception:
                user_manager_available = False

            return {
                "status": "healthy",
                "identity": identity[0].get("name") if identity else None,
                "uptime": resource[0].get("uptime") if resource else None,
                "user_manager": "available"
                if user_manager_available
                else "unavailable",
            }

    # ------------------------------------------------------------------ #
    # User existence / data limit queries
    # ------------------------------------------------------------------ #
    def user_exists(self, username: str) -> bool:
        with self._connect() as api:
            user_resource = self._get_um_user(api)
            return bool(user_resource.get(name=username))

    def get_user_data_limit(self, username: str) -> int:
        """Return the user's current total data limit (transfer cap) in bytes, or 0 if none."""
        with self._connect() as api:
            limitation_name = self._limitation_name(username)
            limitation_resource = self._get_um_limitation(api)
            limitations = limitation_resource.get(name=limitation_name)
            if not limitations:
                return 0
            transfer = limitations[0].get("transfer-limit")
            return int(transfer) if transfer else 0

    # ------------------------------------------------------------------ #
    # User lifecycle
    # ------------------------------------------------------------------ #
    def create_user(
        self,
        username: str,
        password: str,
        shared_users: int | None = None,
    ) -> str:
        """Create a new User Manager user.

        Returns the new user's identifier. If a user already exists, returns the
        existing id rather than failing, so callers can treat create-or-get
        idempotently. `shared_users` sets the maximum number of simultaneous
        sessions for the user (default RouterOS value applies when None).
        """
        with self._connect() as api:
            user_resource = self._get_um_user(api)

            existing = user_resource.get(name=username)
            if existing:
                return self._resolve_id(existing[0])

            params = {
                "name": username,
                "password": password,
            }
            if shared_users is not None:
                params["shared-users"] = str(int(shared_users))

            created = user_resource.add(**params)

            if created and isinstance(created, list) and len(created) > 0:
                new_user = created[0]
            elif isinstance(created, dict):
                new_user = created
            else:
                users = user_resource.get(name=username)
                if not users:
                    raise RuntimeError(
                        f"User {username} created but cannot retrieve it"
                    )
                new_user = users[0]

            return self._resolve_id(new_user)

    def update_user_password(self, username: str, password: str) -> None:
        """Update password for an existing User Manager user."""
        with self._connect() as api:
            user_resource, _, user_id = self._get_um_user_entry(api, username)
            user_resource.set(id=user_id, password=password)

    def set_shared_users(self, username: str, shared_users: int | None) -> None:
        """Set the maximum number of simultaneous sessions for a user.

        Pass None to restore the RouterOS default (1).
        """
        with self._connect() as api:
            user_resource, _, user_id = self._get_um_user_entry(api, username)
            value = str(int(shared_users)) if shared_users is not None else "1"
            user_resource.set(id=user_id, **{"shared-users": value})

    def enable_user(self, username: str) -> None:
        """Enable a User Manager user."""
        with self._connect() as api:
            user_resource, _, user_id = self._get_um_user_entry(api, username)
            user_resource.set(id=user_id, disabled="no")

    def disable_user(self, username: str) -> None:
        """Disable a User Manager user and terminate any active sessions."""
        with self._connect() as api:
            user_resource, _, user_id = self._get_um_user_entry(api, username)
            user_resource.set(id=user_id, disabled="yes")
            # Drop any active session so the change takes effect immediately.
            self._terminate_sessions(api, username)

    def reset_usage(self, username: str) -> None:
        """Reset the User Manager user's accounting counters and re-enable it."""
        with self._connect() as api:
            user_resource, _, user_id = self._get_um_user_entry(api, username)
            # reset-counters is an action command on the user resource.
            try:
                user_resource.call("reset-counters", {"numbers": user_id})
            except Exception:
                # Some ROS versions expose it as a separate command path; ignore failures.
                pass
            user_resource.set(id=user_id, disabled="no")

    def remove_user(self, name: str) -> None:
        """Remove a User Manager user entirely, along with their profile,
        limitation, links and expiry scheduler."""
        with self._connect() as api:
            self._teardown_profile_and_limitation(api, name)

            user_resource = self._get_um_user(api)
            users = user_resource.get(name=name)
            if users:
                user_id = self._resolve_id(users[0])
                if user_id:
                    user_resource.remove(id=user_id)

            # Remove the expiry scheduler if present.
            self._remove_scheduler(api, name)

    # ------------------------------------------------------------------ #
    # Profile / limitation (data cap) provisioning
    # ------------------------------------------------------------------ #
    def _ensure_profile(self, api, username: str) -> str:
        """Create the per-user profile if missing and return its id."""
        profile_resource = self._get_um_profile(api)
        profile_name = self._profile_name(username)

        existing = profile_resource.get(name=profile_name)
        if existing:
            return self._resolve_id(existing[0])

        created = profile_resource.add(name=profile_name, validity="unlimited")
        if created and isinstance(created, list) and created:
            return self._resolve_id(created[0])
        if isinstance(created, dict):
            return self._resolve_id(created)
        return self._resolve_id(profile_resource.get(name=profile_name)[0])

    def set_user_validity(self, username: str, valid_days: int | None) -> None:
        """Set User Manager profile validity for a user.

        - valid_days=None => unlimited
        - valid_days=N    => Nd (calendar validity from first login, handled by UM)
        """
        with self._connect() as api:
            profile_resource = self._get_um_profile(api)
            profile_id = self._ensure_profile(api, username)
            validity = f"{int(valid_days)}d" if valid_days is not None else "unlimited"
            profile_resource.set(id=profile_id, validity=validity)
            # Ensure profile is assigned to user even when only validity is managed.
            self._assign_profile_to_user(api, username, profile_id)

    def _ensure_limitation(
        self, api, username: str, data_limit_bytes: int | None
    ) -> str | None:
        """Create/update the per-user limitation. Returns the limitation id, or
        None when data_limit_bytes is None (no cap)."""
        limitation_resource = self._get_um_limitation(api)
        limitation_name = self._limitation_name(username)

        existing = limitation_resource.get(name=limitation_name)

        if data_limit_bytes is None:
            # No data cap: remove any existing limitation + links.
            if existing:
                self._unlink_limitation_from_profile(
                    api, username, self._resolve_id(existing[0])
                )
                limitation_resource.remove(id=self._resolve_id(existing[0]))
            return None

        if existing:
            limitation_id = self._resolve_id(existing[0])
            limitation_resource.set(
                id=limitation_id, **{"transfer-limit": str(data_limit_bytes)}
            )
            return limitation_id

        created = limitation_resource.add(
            name=limitation_name,
            **{"transfer-limit": str(data_limit_bytes)},
        )
        if created and isinstance(created, list) and created:
            return self._resolve_id(created[0])
        if isinstance(created, dict):
            return self._resolve_id(created)
        return self._resolve_id(limitation_resource.get(name=limitation_name)[0])

    def _link_profile_limitation(
        self, api, username: str, profile_id: str, limitation_id: str
    ) -> None:
        """Idempotently link a limitation to a profile."""
        pl_resource = self._get_um_profile_limitation(api)
        existing = pl_resource.get(
            profile=str(profile_id), limitation=str(limitation_id)
        )
        if existing:
            return
        pl_resource.add(profile=str(profile_id), limitation=str(limitation_id))

    def _unlink_limitation_from_profile(
        self, api, username: str, limitation_id: str | None
    ) -> None:
        if not limitation_id:
            return
        pl_resource = self._get_um_profile_limitation(api)
        for link in pl_resource.get(limitation=str(limitation_id)):
            link_id = self._resolve_id(link)
            if link_id:
                pl_resource.remove(id=link_id)

    def _assign_profile_to_user(self, api, username: str, profile_id: str) -> None:
        """Idempotently assign the profile to the User Manager user."""
        user_profile_resource = self._get_um_user_profile(api)
        _, _, user_id = self._get_um_user_entry(api, username)

        existing = user_profile_resource.get(user=str(user_id), profile=str(profile_id))
        if existing:
            return
        user_profile_resource.add(user=str(user_id), profile=str(profile_id))

    def _ensure_profile_and_limitation(
        self, api, username: str, data_limit_bytes: int | None
    ) -> None:
        """Idempotently provision profile + limitation + links + user assignment."""
        profile_id = self._ensure_profile(api, username)
        limitation_id = self._ensure_limitation(api, username, data_limit_bytes)
        if limitation_id:
            self._link_profile_limitation(api, username, profile_id, limitation_id)
        self._assign_profile_to_user(api, username, profile_id)

    def _teardown_profile_and_limitation(self, api, username: str) -> None:
        """Remove user-profile, profile-limitation, limitation and profile for a user."""
        profile_name = self._profile_name(username)
        limitation_name = self._limitation_name(username)

        profile_resource = self._get_um_profile(api)
        limitation_resource = self._get_um_limitation(api)
        user_profile_resource = self._get_um_user_profile(api)
        pl_resource = self._get_um_profile_limitation(api)

        # Remove user-profile assignments for this profile.
        profiles = profile_resource.get(name=profile_name)
        if profiles:
            profile_id = self._resolve_id(profiles[0])
            for up in user_profile_resource.get(profile=str(profile_id)):
                up_id = self._resolve_id(up)
                if up_id:
                    user_profile_resource.remove(id=up_id)
            for pl in pl_resource.get(profile=str(profile_id)):
                pl_id = self._resolve_id(pl)
                if pl_id:
                    pl_resource.remove(id=pl_id)

        # Remove the limitation + its links.
        limitations = limitation_resource.get(name=limitation_name)
        if limitations:
            limitation_id = self._resolve_id(limitations[0])
            for pl in pl_resource.get(limitation=str(limitation_id)):
                pl_id = self._resolve_id(pl)
                if pl_id:
                    pl_resource.remove(id=pl_id)
            limitation_resource.remove(id=limitation_id)

        # Remove the profile.
        for profile in profiles:
            profile_id = self._resolve_id(profile)
            if profile_id:
                profile_resource.remove(id=profile_id)

    # ------------------------------------------------------------------ #
    # Public data-limit API
    # ------------------------------------------------------------------ #
    def set_user_data_limit(self, username: str, data_limit_gb: float) -> int:
        """Set the user's total data limit (in GB). Returns the cap in bytes."""
        with self._connect() as api:
            self._ensure_user_or_create(api, username)
            data_limit_bytes = self._gb_to_bytes(data_limit_gb)
            self._ensure_profile_and_limitation(api, username, data_limit_bytes)
            return data_limit_bytes

    def update_user_data_limit(
        self, username: str, data_limit_gb: float, *, accumulate: bool
    ) -> int:
        """Update the user's data cap. When accumulate=True the amount is added to
        the existing cap. Returns the new cap in bytes."""
        with self._connect() as api:
            self._ensure_user_or_create(api, username)
            new_limit = self._gb_to_bytes(data_limit_gb)
            if accumulate:
                new_limit += self.get_user_data_limit(username)

            self._ensure_profile_and_limitation(api, username, new_limit)
            return new_limit

    def clear_user_quota(self, username: str) -> None:
        """Remove the data cap for the user (unlimited)."""
        with self._connect() as api:
            self._ensure_profile_and_limitation(api, username, None)

    def _ensure_user_or_create(self, api, username: str) -> None:
        """Make sure the UM user exists; create with an empty password if missing."""
        user_resource = self._get_um_user(api)
        if not user_resource.get(name=username):
            user_resource.add(name=username, password="")

    # ------------------------------------------------------------------ #
    # Sessions / usage (new UM abilities)
    # ------------------------------------------------------------------ #
    def list_sessions(self, username: str, active_only: bool = False) -> list[dict]:
        """Return User Manager sessions for a user (active and/or history)."""
        with self._connect() as api:
            session_resource = self._get_um_session(api)
            sessions = session_resource.get(user=username)
            result = []
            for s in sessions:
                # 'active' is typically a boolean string in UM session entries.
                is_active = s.get("active") in ("true", "yes", "1", True)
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

    def terminate_sessions(self, username: str) -> int:
        """Terminate all active sessions for a user. Returns the number removed."""
        with self._connect() as api:
            return self._terminate_sessions(api, username)

    def _terminate_sessions(self, api, username: str) -> int:
        session_resource = self._get_um_session(api)
        sessions = session_resource.get(user=username)
        count = 0
        for s in sessions:
            is_active = s.get("active") in ("true", "yes", "1", True)
            if not is_active:
                continue
            sid = self._resolve_id(s)
            if sid:
                session_resource.remove(id=sid)
                count += 1
        return count

    def get_user_usage(self, username: str) -> dict:
        """Return the data cap (bytes), consumed (bytes) and remaining (bytes)."""
        with self._connect() as api:
            limit = self.get_user_data_limit(username)
            consumed = 0
            for s in self.list_sessions(username):
                for key in ("bytes_in", "bytes_out", "download", "upload"):
                    val = s.get(key)
                    if val:
                        try:
                            consumed += int(val)
                        except (TypeError, ValueError):
                            pass
            remaining = (limit - consumed) if limit else None
            return {
                "username": username,
                "limit_bytes": limit or None,
                "consumed_bytes": consumed,
                "remaining_bytes": remaining,
            }

    # ------------------------------------------------------------------ #
    # Scheduler (legacy calendar expiry)
    # ------------------------------------------------------------------ #
    def _remove_scheduler(self, api, username: str) -> None:
        scheduler = self._get_scheduler_resource(api)
        schedule_name = self._schedule_name(username)
        existing = scheduler.get(name=schedule_name)
        if existing:
            sched_id = self._resolve_id(existing[0])
            if sched_id:
                scheduler.remove(id=sched_id)

    def schedule_user_disable(self, username: str, run_at: datetime | None) -> None:
        """Create or remove a MikroTik schedule that disables the UM user at the
        given datetime. Pass run_at=None to remove an existing schedule."""
        schedule_name = self._schedule_name(username)

        with self._connect() as api:
            scheduler = self._get_scheduler_resource(api)

            # Always remove any existing entry first to keep it idempotent.
            existing = scheduler.get(name=schedule_name)
            if existing:
                sched_id = self._resolve_id(existing[0])
                if sched_id:
                    scheduler.remove(id=sched_id)

            if run_at is None:
                return

            # Disable the UM user, kill its active session, then self-remove.
            scheduler_script = (
                f"/user-manager/user set [find name={username}] disabled=yes; "
                f"/user-manager/session remove [find user={username}]; "
                f"/system scheduler remove [find name={schedule_name}];"
            )
            scheduler.add(
                name=schedule_name,
                start_time=run_at.strftime("%H:%M:%S"),
                start_date=run_at.strftime("%b/%d/%Y").lower(),
                on_event=scheduler_script,
                interval="00:00:00",
            )


# Backwards-compatible alias so existing imports keep working during the migration.
MikroTikClient = UserManagerClient
