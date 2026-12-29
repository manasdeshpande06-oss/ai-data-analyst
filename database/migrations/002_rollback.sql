-- =============================================================================
-- Rollback 002: Remove Demo Mode Access Table & Demo Role Constraint
-- Non-destructive to normal users, uploaded datasets, and shared `public` data.
-- =============================================================================

BEGIN;

DROP TABLE IF EXISTS app_auth.demo_dataset_access;

-- Remove only sessions and user rows strictly belonging to role='demo'
-- (never delete normal 'user' or 'admin' accounts or their sessions/datasets)
DELETE FROM app_auth.user_sessions
WHERE user_id IN (SELECT id FROM app_auth.users WHERE role = 'demo');

DELETE FROM app_auth.users
WHERE role = 'demo';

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
    ADD CONSTRAINT users_role_check CHECK (role IN ('user', 'admin'));

COMMIT;

