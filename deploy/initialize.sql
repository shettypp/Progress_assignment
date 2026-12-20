\set ON_ERROR_STOP on
-- Fresh database only. psql prompts keep passwords out of arguments and SQL files.
DO $$
BEGIN
  IF current_database() <> 'team_data_hub' OR current_user <> 'tdh_owner'
     OR NOT EXISTS (SELECT FROM pg_stat_ssl WHERE pid = pg_backend_pid() AND ssl)
     OR EXISTS (SELECT FROM pg_roles WHERE rolname = 'tdh_app')
     OR EXISTS (SELECT FROM pg_tables WHERE schemaname = 'public') THEN
    RAISE EXCEPTION 'Check database, owner, TLS, existing tables and role before initialization';
  END IF;
END $$;
\ir ../sql/initialize_production.sql
\prompt 'Organization name: ' org_name
\prompt 'Team name: ' team_name
BEGIN;
DO $$
BEGIN
  IF (SELECT count(*) FROM providers) <> 3 OR EXISTS (SELECT FROM users) THEN
    RAISE EXCEPTION 'Unexpected provider or user data';
  END IF;
END $$;
INSERT INTO organizations (id, name) VALUES ('primary', :'org_name');
INSERT INTO teams (id, organization_id, name, slug)
VALUES ('primary-team', 'primary', :'team_name', 'primary-team');

CREATE ROLE tdh_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE TEMPORARY ON DATABASE team_data_hub FROM PUBLIC;
GRANT CONNECT ON DATABASE team_data_hub TO tdh_app;
GRANT USAGE ON SCHEMA public TO tdh_app;
GRANT SELECT ON organizations, teams, providers TO tdh_app;
GRANT SELECT, INSERT ON users, tracked_sources, collection_runs, raw_data, processed_metrics TO tdh_app;
GRANT UPDATE (role, status, organization_id, team_id) ON users TO tdh_app;
GRANT UPDATE (is_active) ON tracked_sources TO tdh_app;
GRANT UPDATE (status, finished_at, records_collected, error_message) ON collection_runs TO tdh_app;
GRANT UPDATE (payload, payload_expired_at) ON raw_data TO tdh_app;
SET LOCAL password_encryption = 'scram-sha-256';
\password tdh_app
COMMIT;
SELECT (SELECT count(*) FROM providers) AS providers, (SELECT count(*) FROM users) AS users;
