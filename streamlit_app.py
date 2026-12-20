"""Role-based Team Data Hub dashboard."""

from datetime import datetime, timedelta, timezone

import streamlit as st
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.auth.authorization import AccessDenied, require_roles

from app.auth.data_access import (
    assign_user_role,
    create_tracked_source,
    list_collection_runs,
    list_processed_metrics,
    list_team_aggregates,
    list_tracked_sources,
    set_member_status,
    set_tracked_source_active,
    list_organizations,
    list_teams,
    list_users,
)
from app.auth.identity import (
    Account,
    IdentityError,
    provision_or_load_account,
)
from app.auth.streamlit_adapter import verified_claims_from_streamlit_user
from app.db import create_database_engine


def _show_admin_provisioning(engine: Engine, claims: dict) -> None:
    with engine.begin() as connection:
        users = list_users(connection, claims)
        organizations = list_organizations(connection, claims)
        teams = list_teams(connection, claims)

    pending_users = [user for user in users if user["status"] == "pending"]
    if not pending_users:
        st.info("There are currently no accounts awaiting role assignment.")
        return
    if not teams:
        st.warning("Create an organisation and team before assigning tenant roles.")
        return

    st.subheader("Assign a role to a pending account")
    with st.form("assign_pending_role"):
        user = st.selectbox(
            "Google account",
            pending_users,
            format_func=lambda item: f"{item['full_name']} ({item['email']})",
        )
        role = st.selectbox("Role", ["member", "manager", "admin"])
        team = st.selectbox(
            "Team (required for Member or Manager)",
            teams,
            format_func=lambda item: (
                f"{item['name']} — "
                f"{next(org['name'] for org in organizations if org['id'] == item['organization_id'])}"
            ),
        )
        submitted = st.form_submit_button("Assign role")

    if submitted:
        with engine.begin() as connection:
            assign_user_role(
                connection,
                claims,
                user_id=user["id"],
                role=role,
                organization_id=team["organization_id"] if role != "admin" else None,
                team_id=team["id"] if role != "admin" else None,
            )
        st.success("Role assignment saved.")


PROVIDERS = {
    "github-rest": ("GitHub", "repository"),
    "pypi-stats": ("PyPI", "package"),
    "hacker-news-algolia": ("Hacker News", "news_topic"),
}
STALE_AFTER = timedelta(hours=12)


def _show_history(rows: list[dict], now: datetime) -> None:
    if not rows:
        st.info("No observations available in your scope.")
        return

    series = {}
    for row in rows:  # list_processed_metrics returns newest first.
        key = (row["source_id"], row["metric_name"], row["metric_unit"])
        series.setdefault(key, []).append(row)

    latest = [points[0] for points in series.values()]
    if any(now - row["observed_at"] > STALE_AFTER for row in latest):
        st.warning("Stale data: some latest observations are over 12 hours old.")
    st.dataframe([
        {
            "Team": row["team_id"],
            "Source": row["source_name"],
            "Metric": row["metric_name"],
            "Value": row["metric_value"],
            "Unit": row["metric_unit"],
            "Observed": row["observed_at"],
            "Synthetic": bool(row["dimensions"].get("synthetic")),
        }
        for row in latest
    ], hide_index=True)

    def label(key):
        row = series[key][0]
        return f"{row['team_id']} / {row['source_name']} / {key[1]} ({key[2]})"

    key = st.selectbox("Historical observations", list(series), format_func=label,
                       key=rows[0]["provider_id"])
    points = series[key]
    if any(row["dimensions"].get("synthetic") for row in points):
        st.caption("This series includes synthetic data.")
    if len(points) < 2:
        st.caption("A second observation is needed to draw a trend.")
        return
    st.line_chart({
        "Observed": [row["observed_at"] for row in reversed(points)],
        key[1]: [float(row["metric_value"]) for row in reversed(points)],
    }, x="Observed", y=key[1])


def _show_runs(runs: list[dict], now: datetime) -> None:
    if not runs:
        st.caption("No collection runs recorded.")
        return
    teams = {}
    for run in runs:
        scope = (run["organization_id"], run["team_id"])
        teams.setdefault(scope, []).append(run)
    for (org, team), attempts in teams.items():
        success = max(
            (r["finished_at"] for r in attempts if r["status"] == "succeeded"),
            default=None,
        )
        st.text(f"{org} / {team} · Last successful collection: {success or 'None'}")
        if success and now - success > STALE_AFTER:
            st.warning("Stale collection: last success was over 12 hours ago.")
        if attempts[0]["status"] == "running":
            st.info("Collection in progress.")
        if any(r["status"] == "failed" and now - r["started_at"] <= STALE_AFTER
               for r in attempts) or attempts[0]["status"] == "failed":
            st.warning("Collection failure detected. Available data may be incomplete.")


def _show_management(engine, claims, account):
    with engine.begin() as connection:
        members = [u for u in list_users(connection, claims) if u["role"] == "member"]
        sources = list_tracked_sources(connection, claims)

    def member_label(user):
        return f"{user['full_name']} ({user['email']})" if user else "Unassigned"

    if members:
        member = st.selectbox("Member", members, format_func=member_label)
        status = "inactive" if member["status"] == "active" else "active"
        if st.button(f"Set member {status}"):
            with engine.begin() as connection:
                set_member_status(connection, claims, user_id=member["id"], status=status)
            st.rerun()
    if sources:
        source = st.selectbox(
            "Tracked source", sources,
            format_func=lambda s: f"{s['team_id']} / {s['display_name']} ({s['external_id']})",
        )
        if st.button("Disable source" if source["is_active"] else "Enable source"):
            with engine.begin() as connection:
                set_tracked_source_active(
                    connection, claims, source_id=source["id"],
                    is_active=not source["is_active"],
                )
            st.rerun()
    if account.role == "manager":
        with st.form("new_source"):
            provider = st.selectbox("Provider", list(PROVIDERS),
                                    format_func=lambda p: PROVIDERS[p][0])
            external = st.text_input("Repository (owner/name), package or news topic").strip()
            owner = st.selectbox(
                "Assign to", [None] + [u for u in members if u["status"] == "active"],
                format_func=member_label,
            )
            if st.form_submit_button("Track source"):
                if not external:
                    st.warning("Enter a source identifier.")
                    return
                with engine.begin() as connection:
                    create_tracked_source(
                        connection, claims, provider_id=provider,
                        source_type=PROVIDERS[provider][1], external_id=external,
                        display_name=external, assigned_user_id=owner["id"] if owner else None,
                    )
                st.rerun()


def _show_dashboard(engine: Engine, claims: dict, account: Account) -> None:
    st.text(f"Signed in as {account.full_name}")
    if account.status == "pending":
        st.info("Your account is pending Admin approval. No tenant data is available.")
        return
    if account.status == "inactive":
        st.warning("Your account is inactive. Contact an application administrator.")
        return
    require_roles(account, "admin", "manager", "member")
    st.text(f"Role: {account.role} · Organisation: {account.organization_id or 'All'}"
            f" · Team: {account.team_id or 'All'}")
    member = account.role == "member"
    with engine.begin() as connection:
        metrics = list_processed_metrics(connection, claims)
        totals = list_team_aggregates(connection, claims)
        runs = [] if member else list_collection_runs(connection, claims)

    now = datetime.now(timezone.utc)
    st.header({"admin": "Global overview", "manager": "Team overview",
               "member": "My assigned sources"}[account.role])
    st.caption("Demo fixtures are synthetic. PyPI and Hacker News are external "
               "ecosystem signals. These metrics do not measure employee AI adoption.")
    for provider, (name, _) in PROVIDERS.items():
        st.subheader(name)
        rows = [row for row in metrics if row["provider_id"] == provider]
        if member:
            success = max((r["successful_collection_at"] for r in rows
                           if r["successful_collection_at"]), default=None)
            st.text(f"Last successful collection linked to my metrics: {success or 'None'}")
        else:
            _show_runs([r for r in runs if r["provider_id"] == provider], now)
        _show_history(rows, now)

    st.subheader("Team totals")
    st.caption("Each source contributes its latest observation per metric.")
    if totals:
        if any(now - row["oldest_observed_at"] > STALE_AFTER for row in totals):
            st.warning("Team totals include stale observations over 12 hours old.")
        st.dataframe(totals, hide_index=True)
    else:
        st.info("No team totals available.")

    if not member:
        with st.expander("Account and source management"):
            if account.role == "admin":
                _show_admin_provisioning(engine, claims)
            _show_management(engine, claims, account)


def main() -> None:
    st.set_page_config(page_title="Team Data Hub")
    st.title("Team Data Hub")

    if getattr(st.user, "is_logged_in", False) is not True:
        st.button("Sign in with Google", on_click=st.login)
        st.stop()

    try:
        claims = verified_claims_from_streamlit_user(st.user)
        engine = create_database_engine()
        try:
            with engine.begin() as connection:
                account = provision_or_load_account(connection, claims)
            _show_dashboard(engine, claims, account)
        finally:
            engine.dispose()
    except AccessDenied:
        st.error("Access denied. Check your account permissions.")
    except (SQLAlchemyError, RuntimeError, ImportError):
        st.error("Database operation unavailable. Refresh or contact an administrator.")
    except IdentityError as error:
        st.error(str(error))
        st.info("Sign out, then try again with a valid Google account.")

    st.button("Sign out", on_click=st.logout)


if __name__ == "__main__":
    main()
