"""The Django admin: open to OSB's administrators, through their Keycloak token.

Requests go through the whole middleware stack, as behind the gatekeeper: the
token (here a header; the browser sends the ``kc-access`` cookie) is decoded,
the cloudharness middleware resolves the user from it, and the admin site
decides on the realm roles it carries.
"""

from unittest import mock

from django.core.cache import cache
from django.test import TestCase

from workspaces import models
from workspaces.tests.utils import make_user, make_workspace

ADMIN = "11111111-0000-0000-0000-000000000001"
USER = "11111111-0000-0000-0000-000000000002"


def claims_for(token):
    """What the tests' tokens decode to: ``<kc id>:<role>,<role>``."""
    sub, _, roles = token.partition(":")
    return {"sub": sub, "realm_access": {"roles": [r for r in roles.split(",") if r]}}


class AdminSiteTest(TestCase):
    def setUp(self):
        # The middleware caches the users it resolves.
        cache.clear()
        self.addCleanup(cache.clear)
        patcher = mock.patch(
            "cloudharness.auth.keycloak.AuthClient.decode_token", side_effect=lambda token, **kw: claims_for(token)
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        # Syncing the user with Keycloak is not possible here, nor needed.
        sync = mock.patch("cloudharness_django.middleware.get_user_service", side_effect=Exception("no Keycloak"))
        sync.start()
        self.addCleanup(sync.stop)

        self.admin = make_user(ADMIN, username="admin")
        self.user = make_user(USER, username="user")
        self.workspace = make_workspace(user_id=USER, name="Somebody's workspace")

    def get(self, path, token=None):
        headers = {"HTTP_AUTHORIZATION": f"Bearer {token}"} if token else {}
        return self.client.get(path, **headers)

    def test_an_administrator_gets_the_admin(self):
        response = self.get("/admin/", token=f"{ADMIN}:administrator,default-roles-osb2")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "OSB workspaces administration")
        self.assertContains(response, "/admin/workspaces/workspace/")

    def test_an_administrator_manages_any_workspace(self):
        token = f"{ADMIN}:administrator"
        response = self.get("/admin/workspaces/workspace/", token=token)
        self.assertContains(response, "Somebody&#x27;s workspace")
        response = self.get(f"/admin/workspaces/workspace/{self.workspace.id}/change/", token=token)
        self.assertEqual(response.status_code, 200)

        response = self.client.post(
            f"/admin/workspaces/workspace/{self.workspace.id}/delete/",
            {"post": "yes"},
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(models.Workspace.objects.filter(id=self.workspace.id).exists())

    def test_superuser_rights_last_the_request_only(self):
        # The token decides; what cloudharness stores is left to its sync.
        self.get("/admin/", token=f"{ADMIN}:administrator")
        self.admin.refresh_from_db()
        self.assertFalse(self.admin.is_superuser)
        self.assertFalse(self.admin.is_staff)

    def test_other_users_are_refused(self):
        for token in (f"{USER}:default-roles-osb2", f"{USER}:"):
            with self.subTest(token):
                response = self.get("/admin/workspaces/workspace/", token=token)
                self.assertEqual(response.status_code, 302)
                self.assertIn("/admin/login/", response["Location"])

    def test_anonymous_callers_are_refused(self):
        response = self.get("/admin/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

    def test_a_logged_in_administrator_skips_the_login_page(self):
        response = self.get("/admin/login/", token=f"{ADMIN}:administrator")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/admin/")

    def test_staff_marked_by_cloudharness_keep_their_access(self):
        # Holders of the workspaces client roles, synced to is_staff/is_superuser.
        self.user.is_staff = self.user.is_superuser = True
        self.user.save()
        response = self.get("/admin/", token=f"{USER}:")
        self.assertEqual(response.status_code, 200)

    def test_logging_out_ends_the_keycloak_session(self):
        response = self.client.post("/admin/logout/", HTTP_AUTHORIZATION=f"Bearer {ADMIN}:administrator")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/oauth/logout")
