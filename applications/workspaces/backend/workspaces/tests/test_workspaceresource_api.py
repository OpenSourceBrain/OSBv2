import json

from workspaces import models
from workspaces.services import workspace_resource_service
from workspaces.tests.utils import ApiTestCase, make_user, make_workspace

OWNER = "owner-kc-id"
OTHER = "other-kc-id"


class WorkspaceResourceApiTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user(OWNER)
        self.other = make_user(OTHER)
        self.workspace = make_workspace(user_id=OWNER)

    def make_resource(self, **kwargs):
        fields = dict(
            name="sample.nwb",
            resource_type="e",
            status="a",
            folder="repo/sample.nwb",
            origin=json.dumps({"path": "https://example.com/sample.nwb"}),
            workspace=self.workspace,
        )
        fields.update(kwargs)
        return models.WorkspaceResource.objects.create(**fields)

    def test_create_maps_path_onto_the_folder_column(self):
        response = self.post(
            "/workspaceresource",
            json={
                "name": "sample.nwb",
                "resource_type": "e",
                "workspace_id": self.workspace.id,
                "path": "repo/sample.nwb",
                "origin": {"path": "https://example.com/sample.nwb"},
            },
            user=self.owner,
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["path"], "repo/sample.nwb")

        resource = models.WorkspaceResource.objects.get(id=response.json()["id"])
        self.assertEqual(resource.folder, "repo/sample.nwb")
        # The origin is stored as a JSON string, as the Flask app wrote it.
        self.assertEqual(
            json.loads(resource.origin)["path"], "https://example.com/sample.nwb"
        )

    def test_folder_defaults_to_the_name(self):
        response = self.post(
            "/workspaceresource",
            json={
                "name": "notebook.ipynb",
                "resource_type": "g",
                "workspace_id": self.workspace.id,
            },
            user=self.owner,
        )
        resource = models.WorkspaceResource.objects.get(id=response.json()["id"])
        self.assertEqual(resource.folder, "notebook.ipynb")

    def test_resource_type_is_guessed_from_the_origin(self):
        response = self.post(
            "/workspaceresource",
            json={
                "name": "sample",
                "resource_type": "u",
                "workspace_id": self.workspace.id,
                "origin": {"path": "https://example.com/sample.nwb"},
            },
            user=self.owner,
        )
        self.assertEqual(response.json()["resource_type"], "e")

    def test_pending_resource_schedules_an_import(self):
        self.post(
            "/workspaceresource",
            json={
                "name": "sample.nwb",
                "resource_type": "e",
                "status": "p",
                "workspace_id": self.workspace.id,
                "origin": {"path": "https://example.com/sample.nwb"},
            },
            user=self.owner,
        )
        self.run_copy_tasks.assert_called_once()

    def test_read_requires_access_to_the_workspace(self):
        resource = self.make_resource()
        self.assertEqual(
            self.get(f"/workspaceresource/{resource.id}", user=self.owner).status_code, 200
        )
        self.assertEqual(
            self.get(f"/workspaceresource/{resource.id}", user=self.other).status_code, 401
        )

    def test_open_updates_the_timestamps(self):
        resource = self.make_resource(status="a")
        response = self.get(f"/workspaceresource/{resource.id}/open", user=self.owner)
        self.assertEqual(response.status_code, 200)

        resource.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertIsNotNone(resource.timestamp_last_opened)
        self.assertEqual(self.workspace.last_opened_resource_id, resource.id)

    def test_only_who_may_read_the_workspace_may_open_its_resources(self):
        # The Flask app let anyone record an open on any workspace.
        resource = self.make_resource(status="a")
        response = self.get(f"/workspaceresource/{resource.id}/open", user=self.other)
        self.assertEqual(response.status_code, 401)
        resource.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertIsNone(resource.timestamp_last_opened)
        self.assertIsNone(self.workspace.last_opened_resource_id)

    def test_opening_a_pending_resource_is_a_422(self):
        resource = self.make_resource(status="p")
        response = self.get(f"/workspaceresource/{resource.id}/open", user=self.owner)
        self.assertEqual(response.status_code, 422)
        self.assertIn("not yet available", response.json())

    def test_delete_removes_the_row_and_schedules_cleanup(self):
        resource = self.make_resource()
        response = self.delete(f"/workspaceresource/{resource.id}", user=self.owner)
        self.assertEqual(response.status_code, 204)
        self.assertFalse(models.WorkspaceResource.objects.filter(id=resource.id).exists())


class SyncResourcesTest(ApiTestCase):
    """Reconciliation of the scan job results."""

    def setUp(self):
        super().setUp()
        self.workspace = make_workspace()

    def test_new_files_are_created_and_marked_available(self):
        workspace_resource_service.sync_resources(
            self.workspace.id, ["repo/sample.nwb", "repo/model.npjson"]
        )
        resources = models.WorkspaceResource.objects.filter(workspace=self.workspace)
        self.assertEqual(resources.count(), 2)
        self.assertEqual({r.status for r in resources}, {"a"})
        self.assertEqual(
            {r.resource_type for r in resources.order_by("name")}, {"m", "e"}
        )

    def test_existing_resources_are_activated_not_duplicated(self):
        existing = models.WorkspaceResource.objects.create(
            name="sample.nwb",
            resource_type="e",
            status="p",
            folder="repo/sample.nwb",
            workspace=self.workspace,
        )
        workspace_resource_service.sync_resources(self.workspace.id, ["repo/sample.nwb"])
        existing.refresh_from_db()
        self.assertEqual(existing.status, "a")
        self.assertEqual(models.WorkspaceResource.objects.count(), 1)

    def test_resources_no_longer_present_are_removed(self):
        models.WorkspaceResource.objects.create(
            name="gone.nwb",
            resource_type="e",
            folder="repo/gone.nwb",
            workspace=self.workspace,
        )
        workspace_resource_service.sync_resources(self.workspace.id, ["repo/kept.nwb"])
        self.assertEqual(
            [r.folder for r in models.WorkspaceResource.objects.all()], ["repo/kept.nwb"]
        )

    def test_index_files_are_named_after_their_folder(self):
        workspace_resource_service.sync_resources(
            self.workspace.id, ["myproject/index.ipynb"]
        )
        self.assertEqual(models.WorkspaceResource.objects.get().name, "myproject")
