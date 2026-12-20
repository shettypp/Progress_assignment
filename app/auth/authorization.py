"""Central deny-by-default authorization rules for database-backed accounts."""

from app.auth.identity import Account


class AccessDenied(PermissionError):
    """The active database account is not permitted to perform this operation."""


def require_active_account(account: Account) -> Account:
    if account.status != "active" or account.role is None:
        raise AccessDenied("An active, provisioned account is required.")
    return account


def require_roles(account: Account, *allowed_roles: str) -> Account:
    require_active_account(account)
    if account.role not in allowed_roles:
        raise AccessDenied("This account is not permitted to perform that action.")
    return account


def require_team_scope(
    account: Account,
    organization_id: str,
    team_id: str,
) -> None:
    require_active_account(account)
    if account.role == "admin":
        return
    if (
        account.role not in {"manager", "member"}
        or account.organization_id != organization_id
        or account.team_id != team_id
    ):
        raise AccessDenied("The requested organisation or team is outside your scope.")
