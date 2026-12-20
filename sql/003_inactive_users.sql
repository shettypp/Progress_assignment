-- Allow administrators and managers to disable accounts without erasing scope.
ALTER TABLE users DROP CONSTRAINT IF EXISTS users_status_check;
ALTER TABLE users
    ADD CONSTRAINT users_status_check
    CHECK (status IN ('pending', 'active', 'inactive'));

ALTER TABLE users DROP CONSTRAINT IF EXISTS users_scope_by_role_check;
ALTER TABLE users
    ADD CONSTRAINT users_scope_by_role_check
    CHECK (
        (status = 'pending'
            AND role IS NULL
            AND organization_id IS NULL
            AND team_id IS NULL)
        OR
        (status IN ('active', 'inactive') AND role = 'admin'
            AND organization_id IS NULL AND team_id IS NULL)
        OR
        (status IN ('active', 'inactive') AND role IN ('manager', 'member')
            AND organization_id IS NOT NULL AND team_id IS NOT NULL)
    );
