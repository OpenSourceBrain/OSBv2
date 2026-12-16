"""Keycloak identity helpers.

The bearer token is decoded directly, as the Flask app did through connexion's
``x-bearerInfoFunc``, so an authenticated caller is recognised even when the
Django user mirror has not been synced yet.
"""

from cloudharness import log
from cloudharness.auth import AuthClient
from cloudharness.middleware import get_authentication_token

from workspaces.exceptions import Forbidden

# Realm role granting administrative access. The Flask app inconsistently
# checked "admin" for the quota bypass and "administrator" everywhere else;
# "administrator" is the role that exists in the OSB realm.
ADMIN_REALM_ROLE = "administrator"

_auth_client = None


def get_auth_client():
    global _auth_client
    if not _auth_client:
        try:
            _auth_client = AuthClient()
        except Exception as e:
            raise Exception("Keycloak not available") from e
    return _auth_client


def keycloak_user_id(request=None):
    """Keycloak ``sub`` of the caller, or ``None`` when anonymous."""
    authentication_token = get_authentication_token()
    if authentication_token:
        try:
            token = authentication_token.split(" ")[-1]
            user_id = AuthClient.decode_token(token).get("sub", None)
            if user_id:
                return user_id
        except Exception as e:
            log.error(f"Failed to decode authentication token: {e}")

    # Fall back to the user resolved by the cloudharness middleware.
    user = getattr(request, "user", None)
    if user is not None and getattr(user, "is_authenticated", False):
        member = getattr(user, "member", None)
        if member is not None:
            return member.kc_id
    return None


def keycloak_token_claims() -> dict | None:
    """Claims of the caller's token, or ``None`` without a valid one.

    ``decode_token`` verifies the token (signature, expiry, audience), so the
    claims can be trusted. Unlike ``keycloak_user_id`` there is no fallback: a
    caller recognised only through ``request.user`` has no claims.
    """
    authentication_token = get_authentication_token()
    if not authentication_token:
        return None
    try:
        return AuthClient.decode_token(authentication_token.split(" ")[-1]) or None
    except Exception:
        return None


def token_realm_roles() -> set:
    """Realm roles carried by the caller's token; empty without a valid one.

    Reading the roles from the token needs no call to Keycloak, unlike
    ``is_administrator``.
    """
    claims = keycloak_token_claims() or {}
    return set((claims.get("realm_access") or {}).get("roles") or [])


def request_is_administrator(request) -> bool:
    """Whether the authenticated caller holds the ``administrator`` realm role."""
    user = getattr(request, "user", None)
    return bool(user is not None and user.is_authenticated and ADMIN_REALM_ROLE in token_realm_roles())


def owner_for_create(request, requested_owner=None):
    """Owner of an object the caller creates.

    The Flask app stored any ``user_id`` sent in the body, so a user could
    create objects in someone else's name. Only an administrator may now.
    """
    caller = keycloak_user_id(request)
    if requested_owner and requested_owner != caller and not is_administrator(caller):
        raise Forbidden("Only an administrator may create objects owned by another user")
    return requested_owner or caller


def is_administrator(user_id) -> bool:
    if not user_id:
        return False
    try:
        return bool(
            get_auth_client().user_has_realm_role(
                user_id=user_id, role=ADMIN_REALM_ROLE
            )
        )
    except Exception:
        log.warning("Could not check realm role for user %s", user_id, exc_info=True)
        return False
