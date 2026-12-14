from functools import lru_cache

from workspaces.schema import User
from workspaces.services.auth import get_auth_client


def get_user(user_id) -> User:
    """Look up a Keycloak user.

    A placeholder user is returned on failure: every workspace and repository
    payload carries a ``user`` object and the portal dereferences it unguarded.
    """
    try:
        user = get_auth_client().get_user(user_id)
        return User(
            id=user.get("id", ""),
            first_name=user.get("firstName", ""),
            last_name=user.get("lastName", ""),
            username=user.get("username", ""),
            email=user.get("email", ""),
        )
    except Exception:
        return User(id="0")


@lru_cache(maxsize=1024)
def get_user_cached(user_id) -> User:
    return get_user(user_id)
