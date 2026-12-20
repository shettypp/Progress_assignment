"""Narrow adapter for claims exposed by Streamlit's native OIDC session."""

from collections.abc import Mapping
from typing import Any

from app.auth.identity import IdentityError


TRUSTED_CLAIM_NAMES = (
    "iss",
    "sub",
    "email",
    "email_verified",
    "name",
    "iat",
    "exp",
)


def verified_claims_from_streamlit_user(streamlit_user: Any) -> dict[str, Any]:
    """Extract only identity claims from a logged-in Streamlit user object."""
    if getattr(streamlit_user, "is_logged_in", False) is not True:
        raise IdentityError("A Google sign-in is required.")
    to_dict = getattr(streamlit_user, "to_dict", None)
    if not callable(to_dict):
        raise IdentityError("Streamlit did not provide verified identity claims.")
    claims = to_dict()
    if not isinstance(claims, Mapping):
        raise IdentityError("Streamlit did not provide verified identity claims.")
    return {name: claims.get(name) for name in TRUSTED_CLAIM_NAMES}
