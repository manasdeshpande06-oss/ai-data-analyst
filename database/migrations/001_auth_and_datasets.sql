-- =============================================================================
-- Migration 001: Stage 2 Authentication, Sessions, Dataset Ownership & RLS
-- Reversible via database/migrations/001_rollback.sql
-- Non-destructive: preserves all existing `public` e-commerce and `uploaded` data.
-- =============================================================================

BEGIN;

CREATE SCHEMA IF NOT EXISTS app_auth;

-- 1. Users table
CREATE TABLE IF NOT EXISTS app_auth.users (
    id UUID PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role VARCHAR(30) NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. User sessions table (stores SHA-256 hash of refresh tokens + CSRF token)
CREATE TABLE IF NOT EXISTS app_auth.user_sessions (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES app_auth.users(id) ON DELETE CASCADE,
    refresh_token_hash TEXT NOT NULL UNIQUE,
    csrf_token TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_user_sessions_active
    ON app_auth.user_sessions (user_id, revoked_at, expires_at);

-- 3. Dataset metadata & ownership table
CREATE TABLE IF NOT EXISTS app_auth.datasets (
    dataset_id UUID PRIMARY KEY,
    owner_user_id UUID REFERENCES app_auth.users(id) ON DELETE CASCADE,
    display_name VARCHAR(150) NOT NULL,
    physical_table_name VARCHAR(63) NOT NULL UNIQUE,
    physical_schema VARCHAR(63) NOT NULL DEFAULT 'uploaded',
    original_filename VARCHAR(255),
    row_count INTEGER NOT NULL DEFAULT 0,
    column_count INTEGER NOT NULL DEFAULT 0,
    dataset_type VARCHAR(30) NOT NULL CHECK (dataset_type IN ('uploaded', 'demo', 'legacy')),
    status VARCHAR(30) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'restricted', 'archived')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_datasets_owner_status
    ON app_auth.datasets (owner_user_id, status);

CREATE INDEX IF NOT EXISTS idx_datasets_type_status
    ON app_auth.datasets (dataset_type, status);

CREATE UNIQUE INDEX IF NOT EXISTS uq_datasets_owner_display_active
    ON app_auth.datasets (owner_user_id, lower(display_name))
    WHERE status = 'active' AND owner_user_id IS NOT NULL;

-- 4. Register shared e-commerce demo dataset metadata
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

-- 5. Classify pre-existing uploaded tables as restricted legacy datasets
--    and protect them with PostgreSQL Row-Level Security (admin-only).
DO $$
DECLARE
    rec RECORD;
    cnt INTEGER;
    col_cnt INTEGER;
BEGIN
    FOR rec IN
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'uploaded'
          AND table_type = 'BASE TABLE'
    LOOP
        EXECUTE format('SELECT COUNT(*) FROM uploaded.%I', rec.table_name) INTO cnt;
        SELECT COUNT(*) INTO col_cnt
        FROM information_schema.columns
        WHERE table_schema = 'uploaded' AND table_name = rec.table_name;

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
            (
                substr(md5(rec.table_name), 1, 8) || '-' ||
                substr(md5(rec.table_name), 9, 4) || '-' ||
                '4' || substr(md5(rec.table_name), 14, 3) || '-' ||
                '8' || substr(md5(rec.table_name), 18, 3) || '-' ||
                substr(md5(rec.table_name), 21, 12)
            )::uuid,
            NULL,
            initcap(replace(regexp_replace(rec.table_name, '^uploaded_', ''), '_', ' ')),
            rec.table_name,
            'uploaded',
            NULL,
            COALESCE(cnt, 0),
            COALESCE(col_cnt, 0),
            'legacy',
            'restricted'
        )
        ON CONFLICT (physical_table_name) DO NOTHING;

        -- Enable RLS on legacy uploaded table so non-admin queries return 0 rows
        EXECUTE format('ALTER TABLE uploaded.%I ENABLE ROW LEVEL SECURITY', rec.table_name);
        IF NOT EXISTS (
            SELECT 1 FROM pg_policies
            WHERE schemaname = 'uploaded'
              AND tablename = rec.table_name
              AND policyname = 'legacy_admin_only'
        ) THEN
            EXECUTE format(
                'CREATE POLICY legacy_admin_only ON uploaded.%I FOR SELECT TO ai_analyst_readonly USING (current_setting(''app.current_user_role'', true) = ''admin'')',
                rec.table_name
            );
        END IF;
    END LOOP;
END
$$;

-- 6. Strict database role isolation for app_auth
REVOKE ALL ON SCHEMA app_auth FROM PUBLIC, ai_analyst_readonly;
REVOKE ALL ON ALL TABLES IN SCHEMA app_auth FROM PUBLIC, ai_analyst_readonly;

GRANT USAGE ON SCHEMA app_auth TO ai_analyst_ingest;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA app_auth TO ai_analyst_ingest;

COMMIT;

