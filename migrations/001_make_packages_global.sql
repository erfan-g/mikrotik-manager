-- Make the InternetPackage catalog global rather than device-specific.
--
-- Run this once against an existing PostgreSQL database before deploying the
-- application version that removes InternetPackage.device_id.
-- It intentionally stops when duplicate package codes exist, because those
-- rows must be merged or renamed before `code` can become globally unique.

DO $$
BEGIN
    IF EXISTS (
        SELECT code
        FROM internet_packages
        GROUP BY code
        HAVING count(*) > 1
    ) THEN
        RAISE EXCEPTION
            'Cannot make package codes global: duplicate internet_packages.code values exist. Resolve duplicates first.';
    END IF;
END $$;

ALTER TABLE internet_packages
    DROP CONSTRAINT IF EXISTS uq_package_device_code;

ALTER TABLE internet_packages
    ALTER COLUMN device_id DROP NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_internet_packages_code
    ON internet_packages (code);

-- `device_id` is intentionally retained as a nullable legacy column for safe,
-- non-destructive migration. The current application no longer reads or writes it.
