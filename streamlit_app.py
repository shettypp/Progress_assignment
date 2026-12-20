"""Minimal Google sign-in and pending-user provisioning interface."""

import streamlit as st
from sqlalchemy.engine import Engine

from app.auth.data_access import (
    assign_user_role,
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


def _show_account(account: Account) -> None:
    if account.status == "pending":
        st.info("Your account is pending Admin approval. No tenant data is available.")
    elif account.status == "inactive":
        st.warning("Your account is inactive. Contact an application administrator.")
    else:
        st.success(f"Signed in as {account.full_name}.")
        st.write(f"Role: {account.role}")
        if account.role in {"manager", "member"}:
            st.write(f"Team: {account.team_id}")


def main() -> None:
    st.set_page_config(page_title="Team Data Hub sign-in")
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
            _show_account(account)
            if account.status == "active" and account.role == "admin":
                _show_admin_provisioning(engine, claims)
        finally:
            engine.dispose()
    except IdentityError as error:
        st.error(str(error))
        st.info("Sign out, then try again with a valid Google account.")

    st.button("Sign out", on_click=st.logout)


if __name__ == "__main__":
    main()
