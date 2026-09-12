-- Preserve historical consumption when a deleted User Manager user is restored.
-- The offset is added to the newly-created RouterOS account's native counters
-- when reporting local usage and remaining quota.

ALTER TABLE mikrotik_user_mappings
    ADD COLUMN IF NOT EXISTS usage_offset_bytes BIGINT NOT NULL DEFAULT 0;
