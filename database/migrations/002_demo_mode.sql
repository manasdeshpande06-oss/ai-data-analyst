-- =============================================================================
-- Migration 002: Recruiter Demo Mode Role & Per-Account Demo Access Link
-- Reversible via database/migrations/002_rollback.sql
-- Non-destructive: preserves all existing users, uploaded datasets, RLS
-- policies, and the shared `public` e-commerce tables.
-- =============================================================================

BEGIN;

-- 1. Allow dedicated `demo` role on app_auth.users (replacing existing role CHECK constraint)
DO $$
DECLARE
    rec RECORD;
BEGIN
    FOR rec IN
        SELECT c.conname
        FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        WHERE n.nspname = 'app_auth'
          AND t.relname = 'users'
          AND c.contype = 'c'
          AND pg_get_constraintdef(c.oid) ~* '\yrole\y'
    LOOP
        EXECUTE format('ALTER TABLE app_auth.users DROP CONSTRAINT %I', rec.conname);
    END LOOP;
END
$$;

ALTER TABLE app_auth.users
    ADD CONSTRAINT users_role_check CHECK (role IN ('user', 'admin', 'demo'));

-- 2. Track whether the demo user currently has access to the shared demo dataset.
--    Deleting/restoring updates only this per-user access record and never alters
--    or drops the shared `public` e-commerce tables.
CREATE TABLE IF NOT EXISTS app_auth.demo_dataset_access (
    user_id UUID PRIMARY KEY REFERENCES app_auth.users(id) ON DELETE CASCADE,
    dataset_id UUID NOT NULL REFERENCES app_auth.datasets(dataset_id) ON DELETE CASCADE,
    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_demo_dataset_access_dataset
    ON app_auth.demo_dataset_access (dataset_id);

-- 3. Ensure shared demo dataset metadata exists idempotently
INSERT INTO app_auth.datasets (
    dataset_id,
    owner_user_id,
    display_name,
    physical_table_name,
    physical_schema,
    original_filename,
    row_count,
    column_count,
    dataset_type,
    status
)
VALUES (
    '00000000-0000-0000-0000-000000000001',
    NULL,
    'Original E-Commerce Database',
    'ecommerce',
    'public',
    NULL,
    7095,
    0,
    'demo',
    'active'
)
ON CONFLICT (physical_table_name) DO NOTHING;

-- 4. Least-privilege role isolation for app_auth.demo_dataset_access
REVOKE ALL ON TABLE app_auth.demo_dataset_access FROM PUBLIC, ai_analyst_readonly;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE app_auth.demo_dataset_access TO ai_analyst_ingest;

COMMIT;

