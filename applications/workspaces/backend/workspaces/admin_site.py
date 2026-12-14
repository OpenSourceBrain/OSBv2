"""The Django admin, for OSB's administrators.

As in neuroglass, the admin sits behind the gatekeeper: the caller is already
logged in to Keycloak, and the cloudharness middleware resolves ``request.user``
from the token, so there is no Django login. cloudharness grants ``is_staff``
and ``is_superuser`` from the ``workspaces`` client roles, which OSB accounts do
not hold: OSB's administrators are the holders of the ``administrator`` realm
role, the role the API checks and the gatekeeper requires for ``/admin/*``.
They are let in, and act as superusers, on the strength of their token.
"""

from functools import update_wrapper

from django.contrib import admin
from django.contrib.auth import logout as auth_logout
from django.http import HttpResponseRedirect

from workspaces.services.auth import request_is_administrator

GATEKEEPER_LOGOUT_URL = "/oauth/logout"


def act_as_superuser_if_administrator(request):
    """Give an OSB administrator superuser rights for this request.

    The admin checks every model permission with ``user.has_perm``, which a
    superuser passes. Only the in-memory user changes: the token is the source
    of truth, and the flags cloudharness stores are left to its own sync.
    """
    if request_is_administrator(request):
        request.user.is_staff = True
        request.user.is_superuser = True


class WorkspacesAdminSite(admin.AdminSite):
    site_header = "OSB workspaces administration"
    site_title = "OSB workspaces"
    index_title = "Workspaces manager"

    def has_permission(self, request):
        return request.user.is_active and (request.user.is_staff or request_is_administrator(request))

    def admin_view(self, view, cacheable=False):
        protected = super().admin_view(view, cacheable)

        def as_administrator(request, *args, **kwargs):
            act_as_superuser_if_administrator(request)
            return protected(request, *args, **kwargs)

        return update_wrapper(as_administrator, protected)

    def logout(self, request, extra_context=None):
        """Log out of Keycloak, not just of the Django session.

        The cloudharness middleware re-resolves ``request.user`` from the
        ``kc-access`` cookie on every request, so ending the Django session logs
        nobody out: only the gatekeeper's ``/oauth/logout`` ends the Keycloak
        session. GET falls through to Django's POST-only view, as the admin's
        own logout button posts.
        """
        if request.method != "POST":
            return super().logout(request, extra_context)
        auth_logout(request)
        return HttpResponseRedirect(GATEKEEPER_LOGOUT_URL)
