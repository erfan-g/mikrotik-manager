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
    def _gb_to_bytes(gb: int) -> int:
        """Convert gigabytes to bytes."""
        return int(gb) * (1024 ** 3)

    def get_user_limit(self, username: str) -> int:
        """Return the user's current total data limit in bytes, or 0 if none."""
        with self._connect() as api:
            users = api.get_resource('/ip/hotspot/user')
            user = users.get(name=username)
            if not user:
                raise Exception(f"User '{username}' not found")
            limit = user[0].get("limit-bytes-total")
            return int(limit) if limit else 0

    def set_user_limit(self, username: str, data_limit_gb: int) -> None:
        """Set user's total data limit in bytes."""
        with self._connect() as api:
            users = api.get_resource('/ip/hotspot/user')
            user = users.get(name=username)
            if not user:
                raise Exception(f"User '{username}' not found")
            users.set(id=user[0]["id"], **{"limit-bytes-total": self._gb_to_bytes(data_limit_gb)})

    def add_quota(self, username: str, add_bytes: int) -> int:
        """Add data quota (in bytes) to the user's existing limit."""
        current = self.get_user_limit(username)
        new_total = current + add_bytes
        self.set_user_limit(username, new_total)
        return new_total

    def reset_usage(self, username: str) -> None:
        """Reset the usage counters (bytes-in, bytes-out) for the user."""
        with self._connect() as api:
            users = api.get_resource('/ip/hotspot/user')
            user = users.get(name=username)
            if not user:
                raise Exception(f"User '{username}' not found")
            users.call("reset-counter", {"numbers": user[0]["id"]})

    def disable_user(self, username: str):
        """Disable a Hotspot user."""
        with self._connect() as api:
            user_resource = api.get_resource('/ip/hotspot/user')
            # Find the user by name
            users = user_resource.get(name=username)
            if not users:
                raise ValueError(f"User {username} not found")
            user_id = users[0]['.id']
            user_resource.set(id=user_id, disabled="yes")


    def create_disable_schedule(self, username: str, run_at: datetime):
        """
        Create a MikroTik schedule that disables a user at given datetime.
        """
        schedule_name = f"disable-{username}"

        run_time_str = run_at.strftime("%H:%M:%S")
        run_date_str = run_at.strftime("%Y-%m-%d")

        script = f"/ip hotspot user set {username} disabled=yes"

        with self._connect() as api:
            sched = api.get_resource('/system/scheduler')

            # Remove old schedule if exists
            old = sched.get(name=schedule_name)
            if old:
                sched.remove(id=old[0]['.id'])

            # Add new schedule
            sched.add(
                name=schedule_name,
                start_time=run_time_str,
                start_date=run_date_str,
                on_event=script,
                interval="0"  # run once
            )

    def set_user_with_expiry(self, username: str, add_gb: int, valid_days: int):
        """
        Add GB to user limit and set expiration date with auto-disable schedule.
        """

        expiration_time = datetime.now() + timedelta(days=valid_days)

        with self._connect() as api:
            user_resource = api.get_resource('/ip/hotspot/user')

            # Find user
            users = user_resource.get(name=username)
            if not users:
                raise ValueError(f"User {username} not found")

            user = users[0]
            user_id = user[".id"]

            # Update traffic limit
            old_limit = int(user.get("limit-bytes-total", 0))
            new_limit = old_limit + self._gb_to_bytes(add_gb)

            user_resource.set(id=user_id, **{
                "limit-bytes-total": new_limit
            })

        # Create scheduler to disable user at expiry
        self.create_disable_schedule(username, expiration_time)

        return {
            "user": username,
            "new_limit_bytes": new_limit,
            "expires_at": expiration_time
        }