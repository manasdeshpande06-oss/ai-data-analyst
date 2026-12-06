-- =============================================================================
-- Rollback for Migration 001
-- Preserves all `public` e-commerce tables and `uploaded` CSV tables.
-- =============================================================================

BEGIN;

DO $$
DECLARE
    rec RECORD;
BEGIN
    FOR rec IN
        SELECT tablename
        FROM pg_tables
        WHERE schemaname = 'uploaded'
    LOOP
        EXECUTE format('DROP POLICY IF EXISTS legacy_admin_only ON uploaded.%I', rec.tablename);
        EXECUTE format('DROP POLICY IF EXISTS user_isolation_select ON uploaded.%I', rec.tablename);
        EXECUTE format('ALTER TABLE uploaded.%I DISABLE ROW LEVEL SECURITY', rec.tablename);
    END LOOP;
END
$$;

DROP SCHEMA IF EXISTS app_auth CASCADE;

COMMIT;

