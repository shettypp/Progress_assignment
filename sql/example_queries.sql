-- Organization/team/user membership, including globally scoped admins only if
-- the query is changed to use LEFT JOINs.
SELECT
    organization.name AS organization_name,
    team.name AS team_name,
    app_user.full_name,
    app_user.email,
    app_user.role
FROM users AS app_user
JOIN teams AS team
    ON team.id = app_user.team_id
   AND team.organization_id = app_user.organization_id
JOIN organizations AS organization
    ON organization.id = team.organization_id
ORDER BY organization.name, team.name, app_user.full_name;

-- Ecosystem and engineering activity metrics by team (not employee AI usage).
SELECT
    organization.name AS organization_name,
    team.name AS team_name,
    metric.metric_name,
    metric.metric_unit,
    SUM(metric.metric_value) AS metric_total,
    COUNT(*) AS observations
FROM processed_metrics AS metric
JOIN teams AS team
    ON team.id = metric.team_id
   AND team.organization_id = metric.organization_id
JOIN organizations AS organization
    ON organization.id = team.organization_id
GROUP BY organization.name, team.name, metric.metric_name, metric.metric_unit
ORDER BY organization.name, team.name, metric.metric_name, metric.metric_unit;

-- Member detail access is limited to sources assigned to that member.
-- Team aggregates can be queried separately without exposing other members'
-- source-level rows. Replace :member_id with a bound parameter in SQLAlchemy Core.
SELECT
    source.id AS source_id,
    source.display_name,
    metric.metric_name,
    metric.metric_value,
    metric.metric_unit,
    metric.observed_at
FROM users AS member_user
JOIN tracked_sources AS source
    ON source.organization_id = member_user.organization_id
   AND source.team_id = member_user.team_id
   AND source.assigned_user_id = member_user.id
LEFT JOIN processed_metrics AS metric
    ON metric.source_id = source.id
   AND metric.organization_id = source.organization_id
   AND metric.team_id = source.team_id
WHERE member_user.id = :member_id
  AND member_user.role = 'member'
  AND member_user.status = 'active'
ORDER BY source.display_name, metric.observed_at DESC;
