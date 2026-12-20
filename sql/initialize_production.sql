\set ON_ERROR_STOP on
-- Run with psql as the schema owner on a fresh database only.
BEGIN;
DO $$
BEGIN
    IF to_regclass('public.users') IS NOT NULL
       OR to_regclass('public.organizations') IS NOT NULL THEN
        RAISE EXCEPTION 'Fresh database required';
    END IF;
END $$;
SET LOCAL search_path TO public;
\ir 001_schema.sql
INSERT INTO providers (id, name, provider_key)
VALUES
    ('github-rest', 'GitHub REST API', 'github'),
    ('pypi-stats', 'PyPI Stats', 'pypi'),
    ('hacker-news-algolia', 'Hacker News Algolia API', 'hacker-news');
\ir 003_inactive_users.sql
COMMIT;
