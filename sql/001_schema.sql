-- Stage 2 PostgreSQL schema. All timestamps are timezone-aware.

CREATE TABLE IF NOT EXISTS organizations (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT organizations_id_not_blank CHECK (length(trim(id)) > 0),
    CONSTRAINT organizations_name_not_blank CHECK (length(trim(name)) > 0)
);

CREATE TABLE IF NOT EXISTS teams (
    id TEXT PRIMARY KEY,
    organization_id TEXT NOT NULL,
    name TEXT NOT NULL,
    slug TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT teams_organization_fk
        FOREIGN KEY (organization_id) REFERENCES organizations (id),
    CONSTRAINT teams_organization_id_id_unique UNIQUE (organization_id, id),
    CONSTRAINT teams_organization_slug_unique UNIQUE (organization_id, slug),
    CONSTRAINT teams_name_not_blank CHECK (length(trim(name)) > 0),
    CONSTRAINT teams_slug_not_blank CHECK (length(trim(slug)) > 0)
);

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    organization_id TEXT,
    team_id TEXT,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    oidc_subject TEXT NOT NULL UNIQUE,
    role TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT users_team_scope_fk
        FOREIGN KEY (organization_id, team_id)
        REFERENCES teams (organization_id, id),
    CONSTRAINT users_organization_team_id_unique
        UNIQUE (organization_id, team_id, id),
    CONSTRAINT users_role_check
        CHECK (role IS NULL OR role IN ('admin', 'manager', 'member')),
    CONSTRAINT users_status_check CHECK (status IN ('pending', 'active')),
    CONSTRAINT users_scope_by_role_check
        CHECK (
            (status = 'pending'
                AND role IS NULL
                AND organization_id IS NULL
                AND team_id IS NULL)
            OR
            (status = 'active' AND role = 'admin'
                AND organization_id IS NULL AND team_id IS NULL)
            OR
            (status = 'active' AND role IN ('manager', 'member')
                AND organization_id IS NOT NULL AND team_id IS NOT NULL)
        ),
    CONSTRAINT users_name_not_blank CHECK (length(trim(full_name)) > 0),
    CONSTRAINT users_email_not_blank CHECK (length(trim(email)) > 0),
    CONSTRAINT users_oidc_subject_not_blank
        CHECK (length(trim(oidc_subject)) > 0)
);

CREATE INDEX IF NOT EXISTS users_active_team_role_idx
    ON users (organization_id, team_id, role)
    WHERE status = 'active';

CREATE TABLE IF NOT EXISTS providers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    provider_key TEXT NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT providers_name_not_blank CHECK (length(trim(name)) > 0),
    CONSTRAINT providers_key_not_blank CHECK (length(trim(provider_key)) > 0)
);

CREATE TABLE IF NOT EXISTS tracked_sources (
    id TEXT PRIMARY KEY,
    organization_id TEXT NOT NULL,
    team_id TEXT NOT NULL,
    assigned_user_id TEXT,
    provider_id TEXT NOT NULL,
    source_type TEXT NOT NULL,
    external_id TEXT NOT NULL,
    display_name TEXT NOT NULL,
    source_url TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT tracked_sources_team_fk
        FOREIGN KEY (organization_id, team_id)
        REFERENCES teams (organization_id, id),
    CONSTRAINT tracked_sources_assigned_user_fk
        FOREIGN KEY (organization_id, team_id, assigned_user_id)
        REFERENCES users (organization_id, team_id, id),
    CONSTRAINT tracked_sources_provider_fk
        FOREIGN KEY (provider_id) REFERENCES providers (id),
    CONSTRAINT tracked_sources_id_scope_unique
        UNIQUE (id, organization_id, team_id),
    CONSTRAINT tracked_sources_scope_provider_unique
        UNIQUE (id, organization_id, team_id, provider_id),
    CONSTRAINT tracked_sources_external_unique
        UNIQUE (provider_id, source_type, external_id, team_id),
    CONSTRAINT tracked_sources_type_check
        CHECK (source_type IN ('repository', 'package', 'news_topic')),
    CONSTRAINT tracked_sources_external_id_not_blank
        CHECK (length(trim(external_id)) > 0),
    CONSTRAINT tracked_sources_display_name_not_blank
        CHECK (length(trim(display_name)) > 0)
);

CREATE TABLE IF NOT EXISTS collection_runs (
    id TEXT PRIMARY KEY,
    organization_id TEXT NOT NULL,
    team_id TEXT NOT NULL,
    provider_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    attempt_number INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL,
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    records_collected INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT collection_runs_team_fk
        FOREIGN KEY (organization_id, team_id)
        REFERENCES teams (organization_id, id),
    CONSTRAINT collection_runs_provider_fk
        FOREIGN KEY (provider_id) REFERENCES providers (id),
    CONSTRAINT collection_runs_scope_provider_unique
        UNIQUE (id, organization_id, team_id, provider_id),
    CONSTRAINT collection_runs_attempt_unique
        UNIQUE (team_id, provider_id, idempotency_key, attempt_number),
    CONSTRAINT collection_runs_attempt_positive CHECK (attempt_number > 0),
    CONSTRAINT collection_runs_count_nonnegative CHECK (records_collected >= 0),
    CONSTRAINT collection_runs_status_check
        CHECK (status IN ('running', 'succeeded', 'failed')),
    CONSTRAINT collection_runs_completion_check
        CHECK (
            (status = 'running' AND finished_at IS NULL)
            OR
            (status IN ('succeeded', 'failed') AND finished_at IS NOT NULL)
        ),
    CONSTRAINT collection_runs_finish_after_start_check
        CHECK (finished_at IS NULL OR finished_at >= started_at),
    CONSTRAINT collection_runs_failure_message_check
        CHECK (
            status <> 'failed'
            OR (error_message IS NOT NULL AND length(trim(error_message)) > 0)
        ),
    CONSTRAINT collection_runs_idempotency_key_not_blank
        CHECK (length(trim(idempotency_key)) > 0)
);

CREATE TABLE IF NOT EXISTS raw_data (
    id TEXT PRIMARY KEY,
    organization_id TEXT NOT NULL,
    team_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    provider_id TEXT NOT NULL,
    collection_run_id TEXT NOT NULL,
    source_record_key TEXT NOT NULL,
    payload JSONB,
    collected_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    payload_expires_at TIMESTAMPTZ NOT NULL
        DEFAULT (now() + interval '30 days'),
    payload_expired_at TIMESTAMPTZ,
    CONSTRAINT raw_data_source_scope_fk
        FOREIGN KEY (source_id, organization_id, team_id, provider_id)
        REFERENCES tracked_sources (id, organization_id, team_id, provider_id),
    CONSTRAINT raw_data_run_scope_fk
        FOREIGN KEY (collection_run_id, organization_id, team_id, provider_id)
        REFERENCES collection_runs (id, organization_id, team_id, provider_id),
    CONSTRAINT raw_data_id_scope_source_unique
        UNIQUE (id, organization_id, team_id, source_id),
    CONSTRAINT raw_data_run_record_unique
        UNIQUE (collection_run_id, source_id, source_record_key),
    CONSTRAINT raw_data_payload_object_check
        CHECK (payload IS NULL OR jsonb_typeof(payload) = 'object'),
    CONSTRAINT raw_data_expiration_check
        CHECK (
            (payload IS NOT NULL AND payload_expired_at IS NULL)
            OR
            (payload IS NULL AND payload_expired_at IS NOT NULL)
        ),
    CONSTRAINT raw_data_expiry_after_collection_check
        CHECK (payload_expires_at >= collected_at),
    CONSTRAINT raw_data_record_key_not_blank
        CHECK (length(trim(source_record_key)) > 0)
);

CREATE TABLE IF NOT EXISTS processed_metrics (
    id TEXT PRIMARY KEY,
    organization_id TEXT NOT NULL,
    team_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    raw_data_id TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    metric_value NUMERIC NOT NULL,
    metric_unit TEXT NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL,
    dimensions JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT processed_metrics_raw_scope_fk
        FOREIGN KEY (raw_data_id, organization_id, team_id, source_id)
        REFERENCES raw_data (id, organization_id, team_id, source_id),
    CONSTRAINT processed_metrics_source_fk
        FOREIGN KEY (source_id, organization_id, team_id)
        REFERENCES tracked_sources (id, organization_id, team_id),
    CONSTRAINT processed_metrics_retry_unique
        UNIQUE (source_id, metric_name, observed_at),
    CONSTRAINT processed_metrics_name_not_blank
        CHECK (length(trim(metric_name)) > 0),
    CONSTRAINT processed_metrics_unit_not_blank
        CHECK (length(trim(metric_unit)) > 0),
    CONSTRAINT processed_metrics_dimensions_object_check
        CHECK (jsonb_typeof(dimensions) = 'object')
);

CREATE INDEX IF NOT EXISTS tracked_sources_team_active_idx
    ON tracked_sources (organization_id, team_id, is_active);

CREATE INDEX IF NOT EXISTS collection_runs_team_provider_started_idx
    ON collection_runs (organization_id, team_id, provider_id, started_at DESC);

CREATE INDEX IF NOT EXISTS raw_data_source_collected_idx
    ON raw_data (source_id, collected_at DESC);

CREATE INDEX IF NOT EXISTS raw_data_run_idx
    ON raw_data (collection_run_id);

CREATE INDEX IF NOT EXISTS raw_data_payload_expiry_idx
    ON raw_data (payload_expires_at)
    WHERE payload IS NOT NULL;

CREATE INDEX IF NOT EXISTS processed_metrics_team_observed_idx
    ON processed_metrics (organization_id, team_id, observed_at DESC);

CREATE INDEX IF NOT EXISTS processed_metrics_raw_data_idx
    ON processed_metrics (raw_data_id);
