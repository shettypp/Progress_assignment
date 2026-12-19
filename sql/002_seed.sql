-- Fictional demo fixtures only. These are synthetic values, not API responses.

INSERT INTO organizations (id, name)
VALUES
    ('northstar', 'Northstar Analytics (fictional)'),
    ('cedar', 'Cedar Grove Research (fictional)')
ON CONFLICT (id) DO NOTHING;

INSERT INTO teams (id, organization_id, name, slug)
VALUES
    ('northstar-platform', 'northstar', 'Platform Engineering', 'platform'),
    ('northstar-data', 'northstar', 'Data Engineering', 'data'),
    ('cedar-platform', 'cedar', 'Platform Engineering', 'platform')
ON CONFLICT (id) DO NOTHING;

INSERT INTO users (
    id, organization_id, team_id, full_name, email, oidc_subject, role, status
)
VALUES
    ('admin-demo', NULL, NULL, 'Demo Administrator', 'admin@example.test',
        'synthetic-google-sub-admin-demo', 'admin', 'active'),
    ('manager-north-platform', 'northstar', 'northstar-platform',
        'Riley Chen', 'riley.chen@example.test',
        'synthetic-google-sub-manager-north-platform', 'manager', 'active'),
    ('member-ava', 'northstar', 'northstar-platform',
        'Ava Patel', 'ava.patel@example.test',
        'synthetic-google-sub-member-ava', 'member', 'active'),
    ('member-noah', 'northstar', 'northstar-platform',
        'Noah Kim', 'noah.kim@example.test',
        'synthetic-google-sub-member-noah', 'member', 'active'),
    ('manager-north-data', 'northstar', 'northstar-data',
        'Morgan Reed', 'morgan.reed@example.test',
        'synthetic-google-sub-manager-north-data', 'manager', 'active'),
    ('member-mia', 'northstar', 'northstar-data',
        'Mia Brooks', 'mia.brooks@example.test',
        'synthetic-google-sub-member-mia', 'member', 'active'),
    ('manager-cedar-platform', 'cedar', 'cedar-platform',
        'Jordan Ellis', 'jordan.ellis@example.test',
        'synthetic-google-sub-manager-cedar-platform', 'manager', 'active'),
    ('member-lee', 'cedar', 'cedar-platform',
        'Lee Rivera', 'lee.rivera@example.test',
        'synthetic-google-sub-member-lee', 'member', 'active'),
    ('pending-demo', NULL, NULL, 'Pending Demo User', 'pending@example.test',
        'synthetic-google-sub-pending-demo', NULL, 'pending')
ON CONFLICT (id) DO NOTHING;

INSERT INTO providers (id, name, provider_key)
VALUES
    ('github-rest', 'GitHub REST API', 'github'),
    ('pypi-stats', 'PyPI Stats', 'pypi'),
    ('hacker-news-algolia', 'Hacker News Algolia API', 'hacker-news')
ON CONFLICT (id) DO NOTHING;

INSERT INTO tracked_sources (
    id, organization_id, team_id, assigned_user_id, provider_id,
    source_type, external_id, display_name, source_url
)
VALUES
    ('source-north-repo-ava', 'northstar', 'northstar-platform', 'member-ava',
        'github-rest', 'repository', 'northstar-labs/platform-api',
        'Platform API (fictional)', 'https://github.com/northstar-labs/platform-api'),
    ('source-north-repo-noah', 'northstar', 'northstar-platform', 'member-noah',
        'github-rest', 'repository', 'northstar-labs/infra-tools',
        'Infrastructure Tools (fictional)', 'https://github.com/northstar-labs/infra-tools'),
    ('source-north-repo-team', 'northstar', 'northstar-platform', NULL,
        'github-rest', 'repository', 'northstar-labs/shared-docs',
        'Shared Docs (fictional, team-level)', 'https://github.com/northstar-labs/shared-docs'),
    ('source-north-pkg-fastapi', 'northstar', 'northstar-data', NULL,
        'pypi-stats', 'package', 'fastapi',
        'FastAPI ecosystem signal (synthetic)', 'https://pypi.org/project/fastapi/'),
    ('source-north-pkg-pandas', 'northstar', 'northstar-data', 'member-mia',
        'pypi-stats', 'package', 'pandas',
        'Pandas ecosystem signal (synthetic)', 'https://pypi.org/project/pandas/'),
    ('source-cedar-news-ai', 'cedar', 'cedar-platform', 'member-lee',
        'hacker-news-algolia', 'news_topic', 'developer tooling',
        'Developer tooling discussion (synthetic)', NULL),
    ('source-cedar-news-data', 'cedar', 'cedar-platform', NULL,
        'hacker-news-algolia', 'news_topic', 'data platforms',
        'Data platforms discussion (synthetic)', NULL)
ON CONFLICT (id) DO NOTHING;

INSERT INTO collection_runs (
    id, organization_id, team_id, provider_id, idempotency_key, attempt_number,
    status, started_at, finished_at, records_collected, error_message
)
VALUES
    ('run-demo-github-ava', 'northstar', 'northstar-platform', 'github-rest',
        'demo-github-ava-2026-12-18', 1, 'succeeded',
        '2026-12-18 10:00:00+00', '2026-12-18 10:00:03+00', 1, NULL),
    ('run-demo-pypi-failed', 'northstar', 'northstar-data', 'pypi-stats',
        'demo-pypi-data-2026-12-18', 1, 'failed',
        '2026-12-18 10:05:00+00', '2026-12-18 10:05:02+00', 0,
        'Synthetic example of a collection failure'),
    ('run-demo-hn-cedar', 'cedar', 'cedar-platform', 'hacker-news-algolia',
        'demo-hn-cedar-2026-12-18', 1, 'succeeded',
        '2026-12-18 10:10:00+00', '2026-12-18 10:10:04+00', 1, NULL)
ON CONFLICT (id) DO NOTHING;

INSERT INTO raw_data (
    id, organization_id, team_id, source_id, provider_id, collection_run_id,
    source_record_key, payload, collected_at, payload_expires_at
)
VALUES
    ('raw-demo-github-ava', 'northstar', 'northstar-platform',
        'source-north-repo-ava', 'github-rest', 'run-demo-github-ava',
        'synthetic-repository-snapshot-2026-12-18',
        '{"synthetic": true, "notice": "Synthetic seed data; not an API response.", "stars": 42, "open_issues": 3}'::jsonb,
        '2026-12-18 10:00:03+00', '2027-01-17 10:00:03+00'),
    ('raw-demo-hn-cedar', 'cedar', 'cedar-platform',
        'source-cedar-news-ai', 'hacker-news-algolia', 'run-demo-hn-cedar',
        'synthetic-topic-snapshot-2026-12-18',
        '{"synthetic": true, "notice": "Synthetic seed data; not an API response.", "mentions": 7}'::jsonb,
        '2026-12-18 10:10:04+00', '2027-01-17 10:10:04+00')
ON CONFLICT (id) DO NOTHING;

INSERT INTO processed_metrics (
    id, organization_id, team_id, source_id, raw_data_id, metric_name,
    metric_value, metric_unit, observed_at, dimensions
)
VALUES
    ('metric-demo-github-stars', 'northstar', 'northstar-platform',
        'source-north-repo-ava', 'raw-demo-github-ava',
        'repository_stars', 42, 'count', '2026-12-18 00:00:00+00',
        '{"synthetic": true}'::jsonb),
    ('metric-demo-hn-mentions', 'cedar', 'cedar-platform',
        'source-cedar-news-ai', 'raw-demo-hn-cedar',
        'topic_mentions', 7, 'mentions', '2026-12-18 00:00:00+00',
        '{"synthetic": true}'::jsonb)
ON CONFLICT (id) DO NOTHING;
