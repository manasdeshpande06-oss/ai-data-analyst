-- =============================================================================
-- AI DATA ANALYST - CSV INGESTION ROLE & SCHEMA SETUP
-- =============================================================================
-- Run this script manually as a PostgreSQL administrator / superuser:
--   psql -U postgres -d ai_analyst -f database/setup_ingest_role.sql
--
-- IMPORTANT:
--   This script intentionally creates `ai_analyst_ingest` without a password.
--   After running this script, set a strong password interactively in psql:
--     psql -U postgres -d ai_analyst
--     \password ai_analyst_ingest
--   Then add the same password as DB_INGEST_PASSWORD in your .env file.
-- =============================================================================

-- 1. Create a dedicated, non-superuser role for CSV ingestion.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ai_analyst_ingest') THEN
        CREATE ROLE ai_analyst_ingest
            WITH LOGIN
            NOSUPERUSER
            NOCREATEDB
            NOCREATEROLE
            NOREPLICATION;
    END IF;
END
$$;

-- 2. Create an isolated schema for uploaded datasets so uploaded tables never
--    mix with or overwrite the existing e-commerce tables in public.
CREATE SCHEMA IF NOT EXISTS uploaded;

-- 3. Allow the ingestion role to connect and create tables ONLY in `uploaded`.
GRANT CONNECT ON DATABASE ai_analyst TO ai_analyst_ingest;
GRANT USAGE, CREATE ON SCHEMA uploaded TO ai_analyst_ingest;

-- 4. Explicitly ensure the ingestion role has NO write/create/read access
--    to the existing e-commerce schema and tables.
REVOKE CREATE ON SCHEMA public FROM ai_analyst_ingest;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM ai_analyst_ingest;

-- 5. Allow the existing read-only AI query role to discover and SELECT from
--    uploaded tables, while keeping it strictly read-only.
GRANT USAGE ON SCHEMA uploaded TO ai_analyst_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA uploaded TO ai_analyst_readonly;

ALTER DEFAULT PRIVILEGES FOR ROLE ai_analyst_ingest IN SCHEMA uploaded
    GRANT SELECT ON TABLES TO ai_analyst_readonly;

-- 6. Include `uploaded` in the read-only role's search_path so generated SQL
--    can reference uploaded tables cleanly.
ALTER ROLE ai_analyst_readonly SET search_path TO public, uploaded;

