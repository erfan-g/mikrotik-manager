# MikroTik Internet Management Service

A FastAPI-based backend service for managing internet users in **MikroTik RouterOS v7 User Manager**. It manages MikroTik devices, a global catalog of internet packages, users, package assignments, and usage history in PostgreSQL while reading live user state directly from MikroTik routers.

This service is designed to integrate with external enterprise systems such as **BPMS**, portals, or CRMs, and can also be operated standalone via its REST API.

## Features

- Register and manage multiple MikroTik devices
- Check device connectivity and RouterOS v7 User Manager availability
- Define a global catalog of internet packages independent of specific routers
- Lazily provision or update User Manager `Profile` and `Limitation` objects on the target device during charging or reconciliation
- Manage local users and map them to User Manager accounts per device
- Apply internet packages using idempotent charge requests (`request_id`)
- Change passwords, enable/disable accounts, terminate active sessions, update simultaneous session limits, and reset usage counters
- Query quota, usage, remaining volume, and active/historical sessions
- Store usage snapshots, detect manual router modifications during live refresh/snapshot reads, and resolve conflicts via Sync
- Recover users and active packages onto a reset or replacement router (Disaster Recovery & Reconciliation)
- Record structured operational and error logs in PostgreSQL
- Protect all `/api/*` endpoints with timing-safe API Key authentication (`X-API-Key` or `Authorization: Bearer`)

## Architecture

```text
Client / BPMS / Dashboard
       │
       ▼
FastAPI API (API Key Auth)
       │
       ├── PostgreSQL
       │     ├── Devices & global packages
       │     ├── Users & device mappings
       │     ├── Charge requests
       │     ├── Usage snapshots
       │     └── Sync jobs & operation logs
       │
       └── MikroTik RouterOS v7
             └── User Manager
```

The codebase follows a layered structure:

| Path | Responsibility |
| --- | --- |
| `app/api/routers/` | HTTP endpoint definitions and request validation |
| `app/services/` | Business logic, database transactions, and MikroTik orchestration |
| `app/services/mikrotik_client.py` | RouterOS API and User Manager v7 client |
| `app/models/models.py` | SQLAlchemy ORM models and table definitions |
| `app/schemas/schemas.py` | Pydantic request and response schemas |
| `app/core/security.py` | API Key authentication, header parsing, and timing-safe validation |
| `app/core/settings.py` | Environment variable configuration loading |

## Internet Package Model

Packages are managed as a **global service catalog**. Each package maps to a User Manager `Profile` and, when data or speed limits are configured, a `Limitation`.

When a user is charged, the service ensures the package's `Profile`/`Limitation` exists on the target router and assigns that profile to the user, rather than creating a new profile per purchase.

A package definition can include:

- Unique business `code` and display `name`
- Data quota in gigabytes (`data_limit_gb`)
- Validity duration in days (`validity_days`)
- RouterOS speed limit (`rate_limit`, formatted as `rx/tx`, e.g., `10M/2M`)
- Maximum simultaneous sessions (`shared_users`)
- Custom User Manager `profile_name` and `limitation_name`

## Idempotent Charging

The charge endpoint uses `request_id` as a unique idempotency key. Re-submitting the same `request_id` will never apply a package twice:

- If a prior request succeeded (or is in progress), the existing record is returned.
- If a prior request failed, it is re-attempted on the existing record rather than creating a duplicate.
- If the target MikroTik router is unreachable, the charge is recorded as `failed` and the endpoint returns HTTP `502 Bad Gateway`.

Possible charge statuses:

- `pending` — Registered and waiting to be applied
- `in_progress` — Currently being applied on the router
- `success` — Successfully applied on the router
- `failed` — Failed to apply; eligible for retry

## Usage Status & Source of Truth

MikroTik is the source of truth for a user's live access state. The local PostgreSQL database stores mappings, charge history, and point-in-time snapshots.

When refreshing live user status from User Manager, the service inspects:

- Whether the user exists on the device
- Account enabled/disabled state
- Assigned User Manager profile
- Quota limit, consumed bytes, and remaining bytes
- Active session count

If the router's live profile or quota differs from the expected package recorded in PostgreSQL, the mismatch is flagged as a `conflict` on the snapshot and logged. Conflicts can be corrected by running the device Sync endpoint.

## API Overview

Interactive API documentation is available once the server is running:

- Swagger UI: [`/docs`](http://localhost:8000/docs)
- ReDoc: [`/redoc`](http://localhost:8000/redoc)

### Authentication & Security

All endpoints under `/api/*` are protected by **API Key** authentication designed for server-to-server integration (BPMS, portals, scripts, and automation tools):

- **Accepted Headers:** Pass a valid key using either header:
  - `X-API-Key: <your-api-key>`
  - `Authorization: Bearer <your-api-key>`
- **Timing-Attack Protection:** Keys are compared in constant time using `secrets.compare_digest`.
- **Public vs. Protected Routes:**
  - `GET /health` (and OpenAPI docs `/docs`, `/redoc`, `/openapi.json`) are public so container orchestrators and load balancers can run health checks without credentials.
  - All `/api/*` routes require a valid key and return `401 Unauthorized` (with `WWW-Authenticate: Bearer`) when missing or invalid.
- **Multi-Client Keys & Zero-Downtime Rotation:** In addition to `API_KEY`, you can configure a comma-separated list of keys via `API_KEYS` in `.env` (and toggle auth with `AUTH_ENABLED=true|false`).
- **Swagger UI:** Click the **Authorize** button in `/docs` and enter your key under either `APIKeyHeader` or `HTTPBearer`.

### System Health

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health` | Check service availability (unauthenticated) |

### MikroTik Devices

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/api/mikrotiks` | Register a new device (verifies connectivity first) |
| `GET` | `/api/mikrotiks` | List registered devices |
| `GET` | `/api/mikrotiks/{id}` | Get device details |
| `PUT` | `/api/mikrotiks/{id}` | Update device configuration |
| `DELETE` | `/api/mikrotiks/{id}` | Delete a device configuration |
| `GET` | `/api/mikrotiks/{id}/health` | Check live RouterOS connectivity and User Manager availability |
| `POST` | `/api/mikrotiks/{id}/snapshots` | Refresh live status for all users on the device, store snapshots, and return full status list (`list[InternetStatusRead]`) |
| `GET` | `/api/mikrotiks/{id}/snapshots` | Get latest cached status for all users on the device (supports `refresh=false\|true`) |

### Internet Packages

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/api/packages` | Create a package in the global catalog |
| `GET` | `/api/packages` | List global packages (optional `only_active` filter) |
| `GET` | `/api/packages/{id}` | Get a package by ID |
| `PUT` | `/api/packages/{id}` | Update a global package definition |
| `DELETE` | `/api/packages/{id}` | Delete a package from the catalog (existing router profiles are kept) |

### Users

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/api/users` | Create a local user |
| `GET` | `/api/users` | List users (optional `only_active` filter) |
| `POST` | `/api/users/sync` | Manually sync local users to a MikroTik device and update mappings |
| `GET` | `/api/users/{id}` | Get user details |
| `PUT` | `/api/users/{id}` | Update user fields |
| `DELETE` | `/api/users/{id}` | Delete a user and optionally remove from mapped devices |
| `PUT` | `/api/users/{id}/password` | Update password locally and propagate to all mapped devices |
| `GET` | `/api/users/{id}/mappings` | List user-to-device mappings |
| `GET` | `/api/users/{id}/snapshots` | List historical usage snapshots for a user |
| `GET` | `/api/users/{id}/internet-status` | Get quota and consumption status (cached or live) |
| `POST` | `/api/users/{id}/refresh` | Fetch live status from the router, detect conflicts, and store a snapshot |
| `GET` | `/api/users/{id}/sessions` | List User Manager sessions |
| `DELETE` | `/api/users/{id}/sessions` | Terminate active sessions |
| `POST` | `/api/users/{id}/enable` | Enable user on the router |
| `POST` | `/api/users/{id}/disable` | Disable user on the router and drop active sessions |
| `POST` | `/api/users/{id}/reset-usage` | Reset usage counters on the router (if supported) |
| `PATCH` | `/api/users/{id}/shared-users` | Set maximum simultaneous sessions (`shared-users`) |

### Internet Charging

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/api/internet/charge` | Apply a package to a user with an idempotent `request_id` |
| `GET` | `/api/internet/charges` | List charge requests |
| `GET` | `/api/internet/charges/{request_id}` | Get a charge request by `request_id` |
| `POST` | `/api/internet/charges/{request_id}/retry` | Retry a `pending` or `failed` charge request |
| `DELETE` | `/api/internet/charges/{request_id}` | Delete a charge record from PostgreSQL (does not alter live RouterOS access) |

### Sync & Reconciliation

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/api/sync/mikrotiks/{id}` | Reconcile database state with a MikroTik device (restore users/packages & fix conflicts) |
| `GET` | `/api/sync/status` | View active, latest, and recent synchronization jobs |

### Operation Logs

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/logs` | Query operation and error logs |

## API Request Field Reference

### General Conventions

- All `POST`, `PUT`, and `PATCH` request bodies must be valid JSON with `Content-Type: application/json`.
- **Required** fields cause a `422` validation error if omitted; **Optional** fields may be omitted.
- Update requests (`PUT` / `PATCH`) require at least one editable field; empty bodies are rejected.
- Path IDs (e.g., `{id}`) and query IDs (e.g., `device_id`) are integers unless noted otherwise.

### Register Device — `POST /api/mikrotiks`

| Field | Type | Requirement | Description |
| --- | --- | --- | --- |
| `name` | string | Required | Unique device name |
| `host` | string | Required | Router IP address or hostname |
| `username` | string | Required | RouterOS API username |
| `password` | string | Required | RouterOS API password (never returned in API responses) |
| `api_port` | integer | Optional | RouterOS API port (`1`–`65535`, default `8728`) |
| `use_ssl` | boolean | Optional | Enable API-SSL (default `false`) |

Example:

```json
{
  "name": "office-router",
  "host": "192.168.88.1",
  "username": "api-user",
  "password": "change-this-secret",
  "api_port": 8728,
  "use_ssl": false
}
```

`PUT /api/mikrotiks/{id}` accepts the same fields (all optional) plus `is_active` (boolean). If any connection parameter changes, connectivity is re-verified before committing.

### Create Package — `POST /api/packages`

| Field | Type | Requirement | Description |
| --- | --- | --- | --- |
| `code` | string | Required | Unique business code across the catalog |
| `name` | string | Required | Display name |
| `description` | string | Optional | Package description |
| `data_limit_gb` | float (> 0) | Optional | Traffic quota in GB |
| `validity_days` | integer (>= 1) | Optional | Validity period in days |
| `rate_limit` | string | Optional | Speed limit as `download/upload` (e.g., `10M/2M`), mapped to `rate-limit-rx`/`rate-limit-tx` |
| `shared_users` | integer (>= 1) | Optional | Max simultaneous sessions |
| `profile_name` | string | Optional | User Manager profile name (default: `pkg_<code>`) |
| `limitation_name` | string | Optional | User Manager limitation name (default: `lim_<code>` when limits exist) |
| `is_active` | boolean | Optional | Whether package is selectable for new charges (default `true`) |

Example:

```json
{
  "code": "20GB-30D",
  "name": "20GB 30-Day Package",
  "data_limit_gb": 20,
  "validity_days": 30,
  "rate_limit": "10M/10M",
  "shared_users": 1
}
```

`PUT /api/packages/{id}` allows updating `name`, `description`, `data_limit_gb`, `validity_days`, `rate_limit`, `shared_users`, and `is_active`. Updated definitions are pushed to target routers on the next charge or sync. Deleting a package removes only its catalog entry and leaves existing profiles on routers untouched.

### Create User — `POST /api/users`

| Field | Type | Requirement | Description |
| --- | --- | --- | --- |
| `username` | string | Required | Unique username (also used on MikroTik) |
| `bpms_user_id` | string | Optional | Unique user identifier in an external system (e.g., BPMS) |
| `full_name` | string | Optional | User's full display name |
| `password` | string | Optional | Password used when provisioning the user on MikroTik |
| `is_active` | boolean | Optional | Local active flag (default `true`) |

Example:

```json
{
  "username": "ali.ahmadi",
  "bpms_user_id": "customer-1042",
  "full_name": "Ali Ahmadi",
  "password": "user-secret",
  "is_active": true
}
```

`PUT /api/users/{id}` allows updating `bpms_user_id`, `full_name`, `password`, and `is_active` (all optional). `username` is immutable after creation.

### User Operations & Query Parameters

| Endpoint | Required Query Params | Optional Query Params |
| --- | --- | --- |
| `GET /api/users/{id}/snapshots` | — | `device_id`, `limit` (default `50`, max `500`) |
| `GET /api/users/{id}/internet-status` | `device_id` | `refresh` (default `false`) |
| `POST /api/users/{id}/refresh` | `device_id` | — |
| `GET /api/users/{id}/sessions` | `device_id` | `active` (default `false`) |
| `DELETE /api/users/{id}/sessions` | `device_id` | — |
| `POST /api/users/{id}/enable` | `device_id` | — |
| `POST /api/users/{id}/disable` | `device_id` | — |
| `POST /api/users/{id}/reset-usage` | `device_id` | — |
| `PATCH /api/users/{id}/shared-users` | `device_id` | — |
| `DELETE /api/users/{id}` | — | `remove_on_devices` (default `true`) |

Password change body (`PUT /api/users/{id}/password`):

```json
{
  "new_password": "new-user-secret"
}
```

`new_password` is required and is updated on all mapped devices before committing to PostgreSQL. If any router is unreachable, the database is not modified and `502 Bad Gateway` is returned.

`PATCH /api/users/{id}/shared-users` accepts an optional `shared_users` integer (`>= 1`).

### Charge Internet — `POST /api/internet/charge`

| Field | Type | Requirement | Description |
| --- | --- | --- | --- |
| `request_id` | string (1–120) | Required | Unique idempotency key; generate a new value per charge attempt |
| `device_id` | integer | Required | Target MikroTik device ID |
| `user_id` | integer | One of pair | Internal user ID |
| `bpms_user_id` | string | One of pair | External/BPMS user ID |
| `package_id` | integer | One of pair | Internal package ID |
| `package_code` | string | One of pair | Global catalog package code |
| `transaction_id` | string | Optional | External invoice/payment reference (must be unique if provided) |
| `source` | string | Optional | `manual` or `bpms` (default `manual`) |

Charging rules:

1. Provide at least one of `user_id` or `bpms_user_id`.
2. Provide at least one of `package_id` or `package_code`.
3. The selected package must have `is_active: true`.
4. If both internal and external identifiers are provided in the same pair, the internal ID (`user_id` or `package_id`) takes precedence. To avoid ambiguity, send only one per pair.
5. `request_id` guarantees idempotency; `transaction_id` links the charge to an invoice or payment record.

Example using internal IDs:

```json
{
  "request_id": "charge-2026-0001",
  "transaction_id": "invoice-98021",
  "user_id": 5,
  "device_id": 1,
  "package_id": 12,
  "source": "manual"
}
```

Example using external/business IDs:

```json
{
  "request_id": "charge-2026-0002",
  "bpms_user_id": "customer-1042",
  "device_id": 1,
  "package_code": "20GB-30D",
  "source": "bpms"
}
```

`GET /api/internet/charges` supports optional query filters: `user_id`, `device_id`, `status` (`pending`, `in_progress`, `success`, `failed`), `limit` (default `100`, max `500`), and `offset`.

### Manual User Sync — `POST /api/users/sync`

Synchronizes local users to a specific MikroTik router:

| Field | Type | Requirement | Description |
| --- | --- | --- | --- |
| `device_id` | integer | Required | Target MikroTik device ID |
| `user_ids` | list[int] | Optional | Subset of local user IDs (omitting syncs all active users) |
| `create_missing_on_device` | boolean | Optional | When `true` (default), creates missing users in User Manager |

Example:

```json
{
  "device_id": 1,
  "user_ids": [1, 2],
  "create_missing_on_device": true
}
```

The response reports `processed`, `created_on_device`, `already_present`, `failed`, and `errors`.

---

### Full Device Reconciliation & Disaster Recovery — `POST /api/sync/mikrotiks/{id}`

Reconciles PostgreSQL state against a MikroTik device. If a router fails, is factory-reset, replaced, or manually modified in Winbox, a single request restores all active users and packages:

1. **Reconcile Users:** Active users with a valid, non-expired `success` charge who are missing on the router are recreated in User Manager with their stored credentials.
2. **Reconcile Packages:** Missing `Profile` and `Limitation` definitions from the global catalog are re-provisioned on the device.
3. **Conflict Resolution:** If an existing user's profile on the router was manually altered (e.g., via Winbox) and no longer matches their active database package, Sync re-assigns the expected package profile (`assign_package`) and refreshes the expiry schedule.
4. **Absolute Expiry Scheduling:** Because `user-profile.end-time` in User Manager v7 is read-only, Sync creates a `/system/scheduler` job named `um-expire-<username>` so the account is disabled and its sessions are terminated at the exact `valid_until` timestamp.
5. **Preserving Historical Usage in Accounting (`usage_offset_bytes`):** Recreating a deleted User Manager account resets its router-side counters to zero. To keep accounting and reporting continuous, the last recorded `consumed_bytes` from `usage_snapshots` is stored in `mapping.usage_offset_bytes` and added when calculating consumption:
   $$\text{consumed\_bytes} = \text{device\_consumed} + \text{usage\_offset\_bytes}$$
   $$\text{remaining\_bytes} = \max(\text{limit\_bytes} - \text{consumed\_bytes}, 0)$$
   > **Technical Note:** This offset is computed at the application/database layer (accounting & reporting). On the router hardware itself, the package profile is applied with its full limit and router counters start from zero. Time expiry (`valid_until`) is enforced on the router via `/system/scheduler`, whereas hardware data-cap cutoff follows the full profile limit unless disabled externally.
6. **Preserving Router-Only Users (`untracked_on_device`):** Accounts that exist only on MikroTik and are absent from PostgreSQL are left untouched and reported as a count.
7. **Snapshot Capture:** Updated user states are saved to `mikrotik_user_mappings` and `usage_snapshots`.

Example response:

```json
{
  "job_id": 12,
  "device_id": 1,
  "status": "success",
  "users_processed": 25,
  "users_created_on_device": 3,
  "users_skipped_without_active_charge": 1,
  "users_already_on_device": 21,
  "packages_restored": 3,
  "mappings_synced": 24,
  "snapshots_created": 24,
  "untracked_on_device": 2,
  "errors": [],
  "started_at": "2026-09-12T18:00:00Z",
  "finished_at": "2026-09-12T18:00:04Z"
}
```

Inspect active and historical sync runs via `GET /api/sync/status?device_id=1&limit=20`.

---

### Usage Snapshots, Conflict Detection & Resolution

#### Why Snapshots?

Querying MikroTik directly on every dashboard or client request increases API traffic and router CPU load. The service uses a snapshotting pattern backed by `usage_snapshots`:

- **Cached Reads:** `GET /api/users/{id}/internet-status` defaults to `refresh=false`, returning the latest stored snapshot without contacting the router.
- **On-Demand Live Refresh:** Passing `refresh=true` or calling `POST /api/users/{id}/refresh` queries MikroTik live, updates the mapping, and stores a new snapshot.
- **Device-Wide Live Refresh & Cache:** `POST /api/mikrotiks/{id}/snapshots` refreshes every user on the router, stores snapshots, and returns `list[InternetStatusRead]`. `GET /api/mikrotiks/{id}/snapshots` returns cached statuses (or live statuses with `refresh=true`).
- **Usage Timeline:** `GET /api/users/{id}/snapshots?limit=50` returns chronological usage history for reporting and billing.

#### Conflict Detection

Conflict detection does **not** run as a continuous background watcher or real-time webhook; it runs **during live status reads** (`POST /api/users/{id}/refresh`, `GET /api/users/{id}/internet-status?refresh=true`, or `POST /api/mikrotiks/{id}/snapshots`). The router's live state is compared against PostgreSQL expectations:

1. The user's active router profile differs from the expected package profile (e.g., manually edited in Winbox).
2. The router's `limit_bytes` differs from the expected package quota.
3. The user has an active package in PostgreSQL but does not exist on the router.
4. The user has a profile on the router that is not tracked in PostgreSQL.

When a mismatch is detected:

- `has_conflict` is set to `true`.
- A human-readable explanation is stored in `conflict_detail`.
- A `WARNING` log entry with `action = "usage.conflict"` is written to `operation_logs`.

#### Resolving Conflicts via Sync

To restore a router back to the state recorded in PostgreSQL without manual Winbox edits, run `POST /api/sync/mikrotiks/{id}`:

1. The user's active charge in PostgreSQL is treated as the expected configuration.
2. The approved package profile is re-assigned on the router (`assign_package`).
3. The expiry scheduler (`um-expire-<username>`) is refreshed.
4. Mapping status returns to `active` and subsequent status refreshes report `has_conflict = false`.

---

### Log Filtering — `GET /api/logs`

All query parameters are optional:

| Parameter | Type | Allowed Values / Limits |
| --- | --- | --- |
| `action` | string | e.g., `charge.success`, `user.sync`, `usage.conflict`, `device.create` |
| `level` | string | `info`, `warning`, or `error` |
| `request_id` | string | Filter logs tied to a specific charge request |
| `limit` | integer | Default `100`, min `1`, max `500` |
| `offset` | integer | Default `0` |

## Running Locally

### Prerequisites

- Python 3.11+
- PostgreSQL
- Network access to MikroTik RouterOS v7 API (`8728` or `8729` for SSL)
- User Manager enabled on the MikroTik router

### Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` with your environment settings (especially `DATABASE_URL` and `API_KEY`), then start the API:

```bash
uvicorn app.main:app --reload
```

By default, the service listens on `http://127.0.0.1:8000`.

> **Note:** During development, database tables are created automatically on startup via `Base.metadata.create_all`. Add a proper migration tool (such as Alembic) before production deployment.

## Running with Docker

To start both the API and PostgreSQL with Docker Compose:

```bash
docker compose up --build
```

In Docker Compose, set `DATABASE_URL` to use the service hostname `db` rather than `localhost`.

## Typical Workflow

1. Register a MikroTik device via `POST /api/mikrotiks`.
2. Define internet packages once in the global catalog via `POST /api/packages`.
3. Create users via `POST /api/users`.
4. Charge a user with a unique `request_id` via `POST /api/internet/charge`.
5. Check consumption via `GET /api/users/{id}/internet-status` (or `POST /api/mikrotiks/{id}/snapshots` for all users on a device).
6. Review operation history and errors via `GET /api/logs`, and run `POST /api/sync/mikrotiks/{id}` whenever reconciliation or recovery is needed.
