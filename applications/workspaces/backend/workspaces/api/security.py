from typing import Optional

from django.http import HttpRequest
from ninja.security import HttpBearer

from workspaces.services.auth import keycloak_user_id


class BearerAuth(HttpBearer):
    """Authenticates a caller by bearer token or by the gatekeeper's cookie.

    Browsers reaching the API through the gatekeeper carry a ``kc-access``
    cookie rather than an ``Authorization`` header, while the generated API
    clients send the header. The cloudharness middleware accepts either and
    exposes whichever it found, so this only has to bypass ninja's requirement
    that the header be present — the scheme advertised in the OpenAPI document
    stays ``bearer``, which is what the clients are generated against.
    """

    def __call__(self, request: HttpRequest) -> Optional[str]:
        return self.authenticate(request, None)

    def authenticate(self, request: HttpRequest, token: Optional[str]) -> Optional[str]:
        # None makes ninja answer 401.
        return keycloak_user_id(request)


bearer_auth = BearerAuth()
