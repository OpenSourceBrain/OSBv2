"""The credentials the API controllers pass to the repository adapters, as ``auth_token``.

An adapter never looks for a credential itself: it is given ``auth_token`` when a controller decides one is
appropriate, and sends no credentials without it. What a controller passes:

- **Reading a repository** (``repository_auth_token``):
  - GitHub: the caller's own token, from the ``github-token`` cookie, else the deployment's (the workspaces
    secret ``github-token``), which raises GitHub's rate limit.
  - DANDI: none. A stored key would show every caller what its owner may see, and a caller's key may belong
    to another DANDI deployment than the archive browsed.
  - Figshare and BioModels: none.
- **Uploading to DANDI**: the caller's own key, from the ``dandi-api-key`` cookie, if it sent one; without it
  the DANDI adapter signs with the stored credentials the request's ``username`` names, if they are lent to
  the caller's client (``dandi/uploads.py``).

A caller's cookie is read only on a request that a browser did not mark, in its ``Sec-Fetch-Site`` header, as
made by a page of another origin (``caller_credential``). A credential is never returned or logged.
"""

from typing import Optional

from workspaces.services.osbrepository_adapters import githubadapter
from workspaces.services.osbrepository_adapters.adapter_secrets import AdapterSecretError

GITHUB_TOKEN_COOKIE = "github-token"
DANDI_KEY_COOKIE = "dandi-api-key"

# The Sec-Fetch-Site values (Fetch Metadata, which browsers add to every request) of the requests that may use
# the credentials in their cookies: the portal's own (same-origin), a page the user opened directly (none), and
# those of clients that are not browsers, which send no such header. A page on another site, or on another
# subdomain of OSB's (a notebook server, say), can make the browser send OSB's cookies, and SameSite does not
# stop the latter; the browser marks those requests cross-site or same-site. An Authorization header proves
# nothing here: the gatekeeper is set to add one to the requests it forwards for a logged-in browser
# (gogatekeeper's enable-authorization-header, on by default and not overridden in OSB).
TRUSTED_FETCH_SITES = (None, "same-origin", "none")


def caller_credential(request, cookie: str) -> Optional[str]:
    """The credential the caller sent in ``cookie``, unless a browser marks the request as from another origin."""
    if request.headers.get("Sec-Fetch-Site") not in TRUSTED_FETCH_SITES:
        return None
    return (request.COOKIES.get(cookie) or "").strip() or None


def repository_auth_token(request, repository_type) -> Optional[str]:
    """What a controller passes as ``auth_token`` to the adapter reading a repository of ``repository_type``."""
    repository_type = getattr(repository_type, "value", repository_type)
    if repository_type != "github":
        return None
    token = caller_credential(request, GITHUB_TOKEN_COOKIE)
    if token:
        return token
    try:
        return githubadapter.TOKEN.value()
    except AdapterSecretError:
        return None


def cookie_parameter(cookie: str, description: str) -> dict:
    """The OpenAPI description of a credential cookie an operation reads."""
    return {
        "in": "cookie",
        "name": cookie,
        "required": False,
        "schema": {"type": "string"},
        "description": description
        + " Ignored on a request a browser marks as made by a page of another origin "
        "(Sec-Fetch-Site other than same-origin or none).",
    }
