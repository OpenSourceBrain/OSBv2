"""Shared test scaffolding.

Identity comes from real Django users carrying a cloudharness ``Member``, which
is how the middleware presents an authenticated caller in production, so the
tests exercise the same code path rather than a patched-out one. Everything that
reaches outside the process — Keycloak, Kubernetes, Argo, Kafka — is stubbed.
"""

from unittest import mock
from urllib.parse import urlencode

from cloudharness_django.models import Member
from django.contrib.auth.models import User
from django.test import TestCase
from ninja.testing import TestClient

from workspaces import models
from workspaces.api import api
from workspaces.services import user_service, workspace_service

ADMIN_KC_ID = "admin-kc-id"

# Any bearer value works: the token cannot be decoded in tests, so the identity
# falls back to the Member of request.user, exactly as it would for a user whose
# token has already been resolved.
AUTH_HEADERS = {"Authorization": "Bearer test-token"}


def make_user(kc_id, username=None) -> User:
    user = User.objects.create(username=username or kc_id)
    Member.objects.create(user=user, kc_id=kc_id)
    return user


def make_workspace(user_id="owner-kc-id", **kwargs) -> models.Workspace:
    fields = dict(
        name="Workspace One",
        description="Workspace One description",
        user_id=user_id,
        publicable=False,
    )
    fields.update(kwargs)
    return models.Workspace.objects.create(**fields)


def make_repository(**kwargs) -> models.OSBRepository:
    fields = dict(
        name="Repo One",
        repository_type="github",
        content_types="modeling",
        uri="https://github.com/OpenSourceBrain/OSBv2",
        user_id="owner-kc-id",
    )
    fields.update(kwargs)
    return models.OSBRepository.objects.create(**fields)


class ApiTestCase(TestCase):
    """Base case wiring the API client and stubbing the external services."""

    #: kc ids treated as administrators for the duration of the test
    administrators = ()

    #: maximum number of workspaces a user may own
    max_workspaces = 5

    #: stub the workflow service; off, the real workflows are built and only
    #: their submission to Argo has to be intercepted (see ``tests.workflows``)
    stub_workflows = True

    def setUp(self):
        super().setUp()
        self.client_api = TestClient(api)

        # The "volume already ensured" guard lives for the life of the process.
        workspace_service._ensured_volumes.clear()

        # Keycloak: role checks and user lookups.
        auth_client = self.auth_client = mock.MagicMock()
        auth_client.user_has_realm_role.side_effect = (
            lambda user_id=None, role=None: user_id in self.administrators
        )
        auth_client.get_user.side_effect = lambda user_id: {
            "id": user_id,
            "firstName": "Test",
            "lastName": "User",
            "username": user_id,
            "email": f"{user_id}@example.com",
        }
        self._patch("workspaces.services.auth.get_auth_client", return_value=auth_client)
        self._patch(
            "workspaces.services.user_service.get_auth_client",
            return_value=auth_client,
        )
        user_service.get_user_cached.cache_clear()
        self.addCleanup(user_service.get_user_cached.cache_clear)

        # Quotas.
        self._patch(
            "workspaces.services.workspace_service.get_max_workspaces_for_user",
            side_effect=lambda user_id: self.max_workspaces,
        )
        self._patch(
            "workspaces.services.workspace_service.get_pvc_size",
            return_value="1Gi",
        )
        # Per-user quota overrides live in Keycloak: tests get the deployment's
        # defaults, as a user without overrides would (notebook runs read them).
        self._patch(
            "workspaces.services.quota_service.get_user_quotas",
            side_effect=lambda application_config=None, user_id=None: dict(
                application_config.get("harness", {}).get("quotas", {})
            ),
        )

        # Kubernetes volumes.
        self.create_volume = self._patch(
            "workspaces.services.workspace_service.create_volume"
        )
        self.delete_volume = self._patch(
            "workspaces.services.workspace_service.delete_volume"
        )
        self.volume_is_ready = self._patch(
            "workspaces.services.workspace_service.volume_is_ready", return_value=True
        )
        self._patch(
            "workspaces.services.workspace_service.wait_for_volume_ready",
            return_value=True,
        )
        # Volume creation on read happens in a thread in production; run it inline.
        self._patch(
            "workspaces.services.workspace_service.threading.Thread",
            side_effect=lambda target, daemon=None: mock.Mock(start=target),
        )

        # Argo workflows.
        if self.stub_workflows:
            self._stub_workflows()

        # Kafka CDC events.
        self._patch("cloudharness.events.client.EventClient.send_event")

    def _stub_workflows(self):
        self._patch(
            "workspaces.services.workflow_service.get_workspace_workflows",
            return_value=[],
        )
        self._patch("workspaces.services.workflow_service.delete_workspace_workflows")
        self.run_copy_tasks = self._patch(
            "workspaces.services.workflow_service.run_copy_tasks"
        )
        self._patch("workspaces.services.workflow_service.create_copy_task")
        self._patch("workspaces.services.workflow_service.create_scan_task")
        self._patch("workspaces.services.workflow_service.delete_resource")
        self.clone_content = self._patch(
            "workspaces.services.workflow_service.clone_workspaces_content"
        )

    def _patch(self, target, **kwargs):
        patcher = mock.patch(target, **kwargs)
        mocked = patcher.start()
        self.addCleanup(patcher.stop)
        return mocked

    # -- request helpers ---------------------------------------------------

    def get(self, path, user=None, **kwargs):
        return self._request("get", path, user, **kwargs)

    def post(self, path, json=None, user=None, **kwargs):
        return self._request("post", path, user, json=json, **kwargs)

    def put(self, path, json=None, user=None, **kwargs):
        return self._request("put", path, user, json=json, **kwargs)

    def delete(self, path, user=None, **kwargs):
        return self._request("delete", path, user, **kwargs)

    def _request(self, method, path, user, **kwargs):
        if user is not None:
            kwargs.setdefault("headers", AUTH_HEADERS)
            kwargs["user"] = user

        # Anything that isn't a test-client argument is a query parameter.
        params = {
            key: kwargs.pop(key)
            for key in list(kwargs)
            if key not in ("headers", "user", "json", "data", "COOKIES")
        }
        params = {k: v for k, v in params.items() if v is not None}
        if params:
            path = f"{path}?{urlencode(params)}"
        return getattr(self.client_api, method)(path, **kwargs)
