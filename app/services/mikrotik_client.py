from contextlib import contextmanager
from datetime import datetime, timedelta
from routeros_api import RouterOsApiPool

class MikroTikClient:
    """Client for interacting with MikroTik RouterOS API."""

    def __init__(self, host: str, username: str, password: str, port: int = 8728, use_ssl: bool = False):
        self.host = host
        self.username = username
        self.password = password
        self.port = port
        self.use_ssl = use_ssl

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

    @staticmethod
    def _gb_to_bytes(gb: float) -> int:
        """Convert gigabytes to bytes."""
        return int(float(gb) * (1024 ** 3))

    @staticmethod
    def _resolve_id(entry: dict[str, str]) -> str | None:
        """Return MikroTik identifier from entry."""
        return entry.get('.id') or entry.get('id')

    def _get_user_resource(self, api):
        return api.get_resource('/ip/hotspot/user')

    def _get_scheduler_resource(self, api):
        return api.get_resource('/system/scheduler')

    def _get_user_entry(self, api, username: str):
        user_resource = self._get_user_resource(api)
        users = user_resource.get(name=username)
        if not users:
            raise ValueError(f"User {username} not found")

        entry = users[0]
        user_id = self._resolve_id(entry)
        if not user_id:
            raise ValueError("RouterOS response missing user identifier")

        return user_resource, entry, user_id

    @staticmethod
    def _schedule_name(username: str) -> str:
        return f"disable-{username}"

    def check_health(self) -> dict[str, str | None]:
        """Check router connectivity and basic health information."""
        with self._connect() as api:
            identity_resource = api.get_resource('/system/identity')
            resource_resource = api.get_resource('/system/resource')

            identity = identity_resource.get()
            resource = resource_resource.get()

            return {
                "status": "healthy",
                "identity": identity[0].get("name") if identity else None,
                "uptime": resource[0].get("uptime") if resource else None,
            }

    def get_user_limit(self, username: str) -> int:
        """Return the user's current total data limit in bytes, or 0 if none."""
        with self._connect() as api:
            _, user, _ = self._get_user_entry(api, username)
            limit = user.get("limit-bytes-total")
            return int(limit) if limit else 0

    def user_exists(self, username: str) -> bool:
        with self._connect() as api:
            user_resource = self._get_user_resource(api)
            return user_resource.get(name=username)
    
    def create_hotspot_user(self, username: str, password: str) -> int:
        """
        Create a new Hotspot user on the MikroTik router.
        """
        with self._connect() as api:
            user_resource = self._get_user_resource(api)

            # Prepare parameters
            params = {
                "name": username,
                "password": password,
                "profile": "default",
                "disabled": "yes",
            }
            
            # Create the user
            created = user_resource.add(**params)

            # The 'add' method usually returns a list of created resources
            # or a dict with the new user's data. We extract the identifier.
            if created and isinstance(created, list) and len(created) > 0:
                new_user = created[0]
            elif isinstance(created, dict):
                new_user = created
            else:
                # Fallback: fetch the user we just created
                users = user_resource.get(name=username)
                if not users:
                    raise RuntimeError(f"User {username} created but cannot retrieve it")
                new_user = users[0]

            user_id = self._resolve_id(new_user)
            return user_id
        
    def set_user_limit(self, username: str, data_limit_gb: float) -> None:
        """Set user's total data limit in bytes."""
        self.update_user_quota(username=username, data_limit_gb=data_limit_gb, accumulate=False)

    def update_user_quota(self, username: str, data_limit_gb: float, *, accumulate: bool) -> int:
        """Update user's quota. When accumulate=True the amount is added to the existing quota."""
        with self._connect() as api:
            user_resource, user, user_id = self._get_user_entry(api, username)
            new_limit = self._gb_to_bytes(data_limit_gb)
            if accumulate:
                current_limit = int(user.get("limit-bytes-total") or 0)
                new_limit += current_limit

            user_resource.set(id=user_id, **{"limit-bytes-total": str(new_limit)})
            return new_limit

    def clear_user_quota(self, username: str) -> None:
        """Remove data quota limit for the user."""
        with self._connect() as api:
            user_resource, _, user_id = self._get_user_entry(api, username)
            user_resource.set(id=user_id, **{"limit-bytes-total": ""})

    def update_hotspot_password(self, username: str, password: str) -> None:
        """Update password for an existing hotspot user."""
        with self._connect() as api:
            user_resource, _, user_id = self._get_user_entry(api, username)
            user_resource.set(id=user_id, password=password)

    def reset_usage(self, username: str) -> None:
        """Reset the usage counters (bytes-in, bytes-out) for the user."""
        with self._connect() as api:
            user_resource, _, user_id = self._get_user_entry(api, username)
            user_resource.call("reset-counter", {"numbers": user_id})

    def disable_user(self, username: str):
        """Disable a Hotspot user."""
        with self._connect() as api:
            user_resource, _, user_id = self._get_user_entry(api, username)
            user_resource.set(id=user_id, disabled="yes")

    def remove_hotspot_user(self, name: str) -> None:
        """Remove a hotspot user entirely."""
        with self._connect() as api:
            user_resource, _, user_id = self._get_user_entry(api, name)
            user_resource.remove(id=user_id)

    def schedule_user_disable(self, username: str, run_at: datetime | None) -> None:
        """Create or remove a MikroTik schedule that disables a user at the given datetime."""
        schedule_name = self._schedule_name(username)

        with self._connect() as api:
            scheduler = self._get_scheduler_resource(api)

            existing = scheduler.get(name=schedule_name)
            if existing:
                sched_id = self._resolve_id(existing[0])
                if sched_id:
                    scheduler.remove(id=sched_id)

            if run_at is None:
                return
                        
            scheduler_script = (
                f"/ip hotspot user reset-counters [find name={username}]"
                f"/ip hotspot user set [find name={username}] uptime-limit=00:00:01; "
                f"/ip hotspot active remove [find user={username}]; "
                f"/system scheduler remove [find name=limit_{username}]; "
            )
            scheduler.add(
                name=schedule_name,
                start_time=run_at.strftime("%H:%M:%S"),
                start_date=run_at.strftime("%b/%d/%Y").lower(),
                on_event=scheduler_script,
                interval="00:00:00",
            )
            