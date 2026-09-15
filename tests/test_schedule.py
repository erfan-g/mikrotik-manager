"""Manual, live-router scripts for verifying User Manager provisioning.

These are NOT unit tests — they connect to a real RouterOS v7 router with the
user-manager package enabled. Edit the credentials below and run manually, or
import the helpers from another script.

Replaces the previous hotspot-based disable/extend scripts with their
User Manager equivalents.
"""

import datetime

import routeros_api


def get_mikrotik_api(router_ip, api_user, api_password, api_port=8728):
    """Establish a classic RouterOS API connection."""
    connection = routeros_api.RouterOsApiPool(
        router_ip,
        username=api_user,
        password=api_password,
        port=api_port,
        plaintext_login=True,
    )
    return connection, connection.get_api()


def disable_user_in_n_days(router_ip, username, days_valid, api_user="admin", api_password="", api_port=8728):
    """Schedule a User Manager user to be disabled + disconnected after N days."""
    connection, api = get_mikrotik_api(router_ip, api_user, api_password, api_port)

    try:
        um_users = api.get_resource("/user-manager/user")
        user_list = um_users.get(name=username)

        if not user_list:
            print(f"❌ Error: User Manager user '{username}' does not exist.")
            return

        now = datetime.datetime.now()
        expiration_date = now + datetime.timedelta(days=days_valid)

        mikrotik_date = expiration_date.strftime("%b/%d/%Y").lower()
        mikrotik_time = expiration_date.strftime("%H:%M:%S")

        print(f"Setting '{username}' to be disabled on {mikrotik_date} at {mikrotik_time}...")

        scheduler_script = (
            f"/user-manager/user set [find name={username}] disabled=yes; "
            f"/user-manager/session remove [find user={username}]; "
            f"/system scheduler remove [find name=disable-{username}]"
        )

        scheduler = api.get_resource("/system/scheduler")
        existing_sched = scheduler.get(name=f"disable-{username}")

        if existing_sched:
            scheduler.set(
                id=existing_sched[0]["id"],
                start_date=mikrotik_date,
                start_time=mikrotik_time,
                on_event=scheduler_script,
            )
            print(f"✔️ Updated existing scheduler 'disable-{username}'.")
        else:
            scheduler.add(
                name=f"disable-{username}",
                start_date=mikrotik_date,
                start_time=mikrotik_time,
                interval="00:00:00",
                on_event=scheduler_script,
                comment=f"Auto-disable & kick User Manager user {username}",
            )
            print(f"✔️ Created new scheduler 'disable-{username}'.")

        um_users.set(id=user_list[0]["id"], disabled="no")
        print(f"✔️ User '{username}' is enabled and scheduled for suspension.")

    except Exception as e:
        print(f"❌ An error occurred: {e}")
    finally:
        connection.disconnect()


def extend_user_expiration(router_ip, username, days_to_add, api_user="admin", api_password="", api_port=8728):
    """Extend an existing User Manager disable scheduler by N days."""
    connection, api = get_mikrotik_api(router_ip, api_user, api_password, api_port)

    try:
        scheduler = api.get_resource("/system/scheduler")
        existing_sched = scheduler.get(name=f"disable-{username}")

        if not existing_sched:
            print(f"❌ Error: No existing scheduled expiration for 'disable-{username}'.")
            return

        sched_date_str = existing_sched[0]["start-date"]
        sched_time_str = existing_sched[0]["start-time"]

        current_expiry = datetime.datetime.strptime(
            f"{sched_date_str} {sched_time_str}", "%b/%d/%Y %H:%M:%S"
        )

        new_expiry = current_expiry + datetime.timedelta(days=days_to_add)
        new_mikrotik_date = new_expiry.strftime("%b/%d/%Y").lower()
        new_mikrotik_time = new_expiry.strftime("%H:%M:%S")

        scheduler.set(
            id=existing_sched[0]["id"],
            start_date=new_mikrotik_date,
            start_time=new_mikrotik_time,
        )

        um_users = api.get_resource("/user-manager/user")
        user_list = um_users.get(name=username)
        if user_list:
            um_users.set(id=user_list[0]["id"], disabled="no")

        print(
            f"✔️ Extended '{username}' by {days_to_add} days. "
            f"New expiry: {new_mikrotik_date} at {new_mikrotik_time}"
        )

    except Exception as e:
        print(f"❌ An error occurred: {e}")
    finally:
        connection.disconnect()


def create_um_user_with_quota(router_ip, username, password, data_limit_gb, days_valid,
                              api_user="admin", api_password="", api_port=8728):
    """End-to-end manual check: create a UM user, set a data cap, schedule expiry."""
    connection, api = get_mikrotik_api(router_ip, api_user, api_password, api_port)
    try:
        data_limit_bytes = int(data_limit_gb * (1024 ** 3))
        profile_name = f"pf_{username}"
        limitation_name = f"lim_{username}"

        um_user = api.get_resource("/user-manager/user")
        um_profile = api.get_resource("/user-manager/profile")
        um_limitation = api.get_resource("/user-manager/limitation")
        um_pl = api.get_resource("/user-manager/profile-limitation")
        um_up = api.get_resource("/user-manager/user-profile")

        # 1. User
        if not um_user.get(name=username):
            um_user.add(name=username, password=password)
            print(f"✔️ Created UM user '{username}'.")
        else:
            print(f"ℹ️ UM user '{username}' already exists.")

        # 2. Profile
        if not um_profile.get(name=profile_name):
            um_profile.add(name=profile_name, default="yes")
            print(f"✔️ Created profile '{profile_name}'.")

        # 3. Limitation
        existing_lim = um_limitation.get(name=limitation_name)
        if existing_lim:
            um_limitation.set(id=existing_lim[0]["id"], transfer=str(data_limit_bytes))
        else:
            um_limitation.add(name=limitation_name, transfer=str(data_limit_bytes))
        print(f"✔️ Set limitation '{limitation_name}' to {data_limit_gb}GB.")

        # 4. Link limitation to profile
        profile_id = um_profile.get(name=profile_name)[0]["id"]
        limitation_id = um_limitation.get(name=limitation_name)[0]["id"]
        if not um_pl.get(profile=profile_id, limitation=limitation_id):
            um_pl.add(profile=profile_id, limitation=limitation_id)

        # 5. Assign profile to user
        user_id = um_user.get(name=username)[0]["id"]
        if not um_up.get(user=user_id, profile=profile_id):
            um_up.add(user=user_id, profile=profile_id)

        # 6. Schedule expiry
        connection.disconnect()
        disable_user_in_n_days(router_ip, username, days_valid, api_user, api_password, api_port)

    except Exception as e:
        print(f"❌ An error occurred: {e}")
        connection.disconnect()


if __name__ == "__main__":
    # Edit these for your router and run manually.
    ROUTER_IP = "192.168.122.229"
    API_USER = "admin"
    API_PASSWORD = "2"
    API_PORT = 8728

    TARGET_USER = "erfan"

    # Full end-to-end manual check:
    # create_um_user_with_quota(
    #     router_ip=ROUTER_IP,
    #     username=TARGET_USER,
    #     password="secret",
    #     data_limit_gb=5,
    #     days_valid=3,
    #     api_user=API_USER,
    #     api_password=API_PASSWORD,
    #     api_port=API_PORT,
    # )

    extend_user_expiration(
        router_ip=ROUTER_IP,
        username=TARGET_USER,
        days_to_add=2,
        api_user=API_USER,
        api_password=API_PASSWORD,
        api_port=API_PORT,
    )
