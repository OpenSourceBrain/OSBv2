from unittest import mock

from workspaces import models
from workspaces.tests.utils import ADMIN_KC_ID, ApiTestCase, make_user, make_workspace

OWNER = "owner-kc-id"
OTHER = "other-kc-id"


class WorkspaceListTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user(OWNER)
        self.other = make_user(OTHER)
        self.private = make_workspace(user_id=OWNER, name="Private one")
        self.public = make_workspace(
            user_id=OWNER, name="Public one", publicable=True
        )
        self.foreign = make_workspace(user_id=OTHER, name="Someone else's")

    def names(self, response):
        return sorted(w["name"] for w in response.json()["workspaces"])

    def test_envelope_shape(self):
        response = self.get("/workspace")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(
            set(body["pagination"]), {"current_page", "number_of_pages", "total"}
        )
        self.assertIn("workspaces", body)
        # The portal dereferences these on every list item.
        for workspace in body["workspaces"]:
            self.assertIsInstance(workspace["resources"], list)
            self.assertIsInstance(workspace["tags"], list)
            self.assertIn("user", workspace)
            self.assertIn("timestamp_updated", workspace)

    def test_anonymous_sees_only_public_workspaces(self):
        self.assertEqual(self.names(self.get("/workspace")), ["Public one"])

    def test_owner_sees_own_workspaces(self):
        self.assertEqual(
            self.names(self.get("/workspace", user=self.owner)),
            ["Private one", "Public one"],
        )

    def test_collaborator_sees_shared_workspace(self):
        models.WorkspaceCollaborator.objects.create(
            user_id=OTHER, workspace=self.private
        )
        self.assertIn("Private one", self.names(self.get("/workspace", user=self.other)))

    def test_administrator_sees_everything(self):
        self.administrators = (ADMIN_KC_ID,)
        admin = make_user(ADMIN_KC_ID)
        self.assertEqual(len(self.get("/workspace", user=admin).json()["workspaces"]), 3)

    def test_publicable_filter_bypasses_the_user_restriction(self):
        response = self.get("/workspace", user=self.other, q="publicable=true")
        self.assertEqual(self.names(response), ["Public one"])

    def test_name_filter_also_matches_tags(self):
        tag = models.Tag.objects.create(tag="neuroscience")
        self.foreign.tags.add(tag)
        self.foreign.publicable = True
        self.foreign.save()
        response = self.get("/workspace", q="name__like=neuroscience")
        self.assertEqual(self.names(response), ["Someone else's"])

    def test_tags_filter_requires_every_tag(self):
        first = models.Tag.objects.create(tag="a")
        second = models.Tag.objects.create(tag="b")
        self.public.tags.add(first, second)
        self.assertEqual(self.names(self.get("/workspace", tags="a+b")), ["Public one"])
        self.assertEqual(self.names(self.get("/workspace", tags="a+missing")), [])

    def test_results_are_not_duplicated_by_joins(self):
        self.public.tags.add(
            models.Tag.objects.create(tag="x"), models.Tag.objects.create(tag="y")
        )
        self.assertEqual(self.get("/workspace").json()["pagination"]["total"], 1)

    def test_page_past_the_end_is_a_404(self):
        # The python client library pages until the API errors.
        self.assertEqual(self.get("/workspace", page=99).status_code, 404)

    def test_malformed_query_is_a_400(self):
        self.assertEqual(self.get("/workspace", q="nonsense").status_code, 400)


class WorkspaceReadTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user(OWNER)
        self.other = make_user(OTHER)
        self.workspace = make_workspace(user_id=OWNER)

    def test_owner_can_read(self):
        response = self.get(f"/workspace/{self.workspace.id}", user=self.owner)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["name"], "Workspace One")

    def test_other_user_is_not_authorized(self):
        response = self.get(f"/workspace/{self.workspace.id}", user=self.other)
        self.assertEqual(response.status_code, 401)

    def test_public_workspace_is_readable_anonymously(self):
        self.workspace.publicable = True
        self.workspace.save()
        self.assertEqual(self.get(f"/workspace/{self.workspace.id}").status_code, 200)

    def test_missing_workspace_is_reported_as_unauthorized(self):
        # Existence of private workspaces is not leaked, as in the Flask app.
        self.assertEqual(self.get("/workspace/999", user=self.owner).status_code, 401)

    def test_reading_ensures_the_volume_for_the_owner_only(self):
        self.get(f"/workspace/{self.workspace.id}", user=self.owner)
        self.create_volume.assert_called_once()
        self.create_volume.reset_mock()

        self.workspace.publicable = True
        self.workspace.save()
        self.get(f"/workspace/{self.workspace.id}", user=self.other)
        self.create_volume.assert_not_called()

    def test_pending_resource_reports_import_progress(self):
        models.WorkspaceResource.objects.create(
            name="sample.nwb", status="p", resource_type="e", workspace=self.workspace
        )
        response = self.get(f"/workspace/{self.workspace.id}", user=self.owner)
        synthetic = [r for r in response.json()["resources"] if r["id"] == -1]
        self.assertEqual(len(synthetic), 1)
        self.assertEqual(synthetic[0]["name"], "Importing resources into workspace")


class WorkspaceWriteTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user(OWNER)
        self.other = make_user(OTHER)

    def payload(self, **kwargs):
        body = {"name": "New workspace", "description": "A description"}
        body.update(kwargs)
        return body

    def test_create_requires_authentication(self):
        self.assertEqual(self.post("/workspace", json=self.payload()).status_code, 401)

    def test_a_gatekeeper_session_is_accepted_without_a_bearer_header(self):
        # Browsers coming through the gatekeeper carry the kc-access cookie
        # instead of an Authorization header; the middleware resolves it into
        # the request user before the endpoint runs.
        response = self.client_api.post(
            "/workspace", json=self.payload(), user=self.owner
        )
        self.assertEqual(response.status_code, 201)

    def test_create_sets_the_owner_and_volume(self):
        response = self.post("/workspace", json=self.payload(), user=self.owner)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["user_id"], OWNER)
        self.create_volume.assert_called_once()

    def test_create_in_another_users_name_is_forbidden(self):
        # The Flask app stored whatever user_id the body carried.
        response = self.post("/workspace", json=self.payload(user_id=OTHER), user=self.owner)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(models.Workspace.objects.filter(user_id=OTHER).exists())

    def test_create_naming_the_caller_as_owner_is_accepted(self):
        response = self.post("/workspace", json=self.payload(user_id=OWNER), user=self.owner)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["user_id"], OWNER)

    def test_an_administrator_may_create_in_another_users_name(self):
        self.administrators = (ADMIN_KC_ID,)
        admin = make_user(ADMIN_KC_ID)
        response = self.post("/workspace", json=self.payload(user_id=OTHER), user=admin)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["user_id"], OTHER)

    def test_create_resolves_tags_without_duplicating_them(self):
        existing = models.Tag.objects.create(tag="shared")
        self.post(
            "/workspace",
            json=self.payload(tags=[{"tag": "shared"}, {"tag": "fresh"}]),
            user=self.owner,
        )
        self.assertEqual(models.Tag.objects.filter(tag="shared").count(), 1)
        self.assertEqual(models.Tag.objects.count(), 2)
        self.assertEqual(models.Tag.objects.get(tag="shared").id, existing.id)

    def test_quota_exceeded_is_a_405(self):
        # The portal keys its "quota exceeded" dialog off this status.
        self.max_workspaces = 1
        make_workspace(user_id=OWNER)
        response = self.post("/workspace", json=self.payload(), user=self.owner)
        self.assertEqual(response.status_code, 405)

    def test_administrators_bypass_the_quota(self):
        self.max_workspaces = 0
        self.administrators = (ADMIN_KC_ID,)
        admin = make_user(ADMIN_KC_ID)
        response = self.post("/workspace", json=self.payload(), user=admin)
        self.assertEqual(response.status_code, 201)

    def test_only_the_owner_may_update(self):
        workspace = make_workspace(user_id=OWNER)
        path = f"/workspace/{workspace.id}"
        self.assertEqual(
            self.put(path, json=self.payload(name="Renamed"), user=self.other).status_code,
            401,
        )
        response = self.put(path, json=self.payload(name="Renamed"), user=self.owner)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["name"], "Renamed")

    def test_update_does_not_touch_resources(self):
        workspace = make_workspace(user_id=OWNER)
        models.WorkspaceResource.objects.create(
            name="keep.nwb", resource_type="e", workspace=workspace
        )
        self.put(f"/workspace/{workspace.id}", json=self.payload(), user=self.owner)
        self.assertEqual(workspace.resources.count(), 1)

    def test_delete_removes_the_workspace_and_its_volume(self):
        workspace = make_workspace(user_id=OWNER)
        response = self.delete(f"/workspace/{workspace.id}", user=self.owner)
        self.assertEqual(response.status_code, 204)
        self.assertFalse(models.Workspace.objects.filter(id=workspace.id).exists())
        self.delete_volume.assert_called_once_with(f"workspace-{workspace.id}")

    def test_other_user_may_not_delete(self):
        workspace = make_workspace(user_id=OWNER)
        self.assertEqual(
            self.delete(f"/workspace/{workspace.id}", user=self.other).status_code, 401
        )


class WorkspaceCloneTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user(OWNER)
        self.other = make_user(OTHER)
        self.source = make_workspace(user_id=OWNER, publicable=True, featured=True)
        self.source.tags.add(models.Tag.objects.create(tag="kept"))

    def test_clone_creates_a_private_copy_owned_by_the_caller(self):
        response = self.put(f"/workspace/{self.source.id}/clone", user=self.other)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["name"], "Clone of Workspace One")
        self.assertEqual(body["user_id"], OTHER)
        self.assertFalse(body["publicable"])
        self.assertFalse(body["featured"])
        self.assertEqual([t["tag"] for t in body["tags"]], ["kept"])
        self.clone_content.assert_called_once_with(self.source.id, body["id"])

    def test_clone_does_not_move_the_source_gallery(self):
        models.WorkspaceImage.objects.create(image="a.png", workspace=self.source)
        self.put(f"/workspace/{self.source.id}/clone", user=self.other)
        self.assertEqual(self.source.gallery.count(), 1)

    def test_clone_of_a_missing_workspace_is_a_404(self):
        self.assertEqual(self.put("/workspace/999/clone", user=self.owner).status_code, 404)

    def test_a_private_workspace_is_cloned_only_by_who_may_read_it(self):
        # The Flask app cloned private workspaces for anyone, files included.
        self.source.publicable = False
        self.source.save()
        response = self.put(f"/workspace/{self.source.id}/clone", user=self.other)
        self.assertEqual(response.status_code, 401)
        self.assertFalse(models.Workspace.objects.filter(user_id=OTHER).exists())
        self.clone_content.assert_not_called()

        response = self.put(f"/workspace/{self.source.id}/clone", user=self.owner)
        self.assertEqual(response.status_code, 200)

    def test_a_refused_clone_does_not_depend_on_the_quota(self):
        self.source.publicable = False
        self.source.save()
        self.max_workspaces = 0
        self.assertEqual(
            self.put(f"/workspace/{self.source.id}/clone", user=self.other).status_code,
            401,
        )

    def test_clone_respects_the_quota(self):
        self.max_workspaces = 0
        self.assertEqual(
            self.put(f"/workspace/{self.source.id}/clone", user=self.other).status_code,
            405,
        )


class WorkspaceOpenTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user(OWNER)
        self.workspace = make_workspace(user_id=OWNER)

    def test_ready_volume_returns_ok(self):
        response = self.get(f"/workspace/{self.workspace.id}/open", user=self.owner)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(), {"status": "ready", "workspace_id": self.workspace.id}
        )

    def test_unready_volume_returns_503(self):
        # The portal retries on this exact payload.
        self.volume_is_ready.return_value = False
        with mock.patch(
            "workspaces.services.workspace_service.wait_for_volume_ready",
            return_value=False,
        ):
            response = self.get(f"/workspace/{self.workspace.id}/open", user=self.owner)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"], "volume_not_ready")

    def test_missing_workspace_is_a_404(self):
        # Unlike a plain read, opening distinguishes missing from unauthorized.
        self.assertEqual(self.get("/workspace/999/open", user=self.owner).status_code, 404)


class WorkspaceImportTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user(OWNER)
        self.workspace = make_workspace(user_id=OWNER)

    def test_import_schedules_copy_tasks(self):
        response = self.post(
            f"/workspace/{self.workspace.id}/import",
            json={"resourceorigins": [{"path": "https://example.com/file.nwb"}]},
            user=self.owner,
        )
        self.assertEqual(response.status_code, 200)
        self.run_copy_tasks.assert_called_once()

    def test_empty_body_triggers_a_rescan(self):
        response = self.post(
            f"/workspace/{self.workspace.id}/import", json={}, user=self.owner
        )
        self.assertEqual(response.status_code, 200)
        # No copy tasks, just the scan the workflow always appends.
        workspace_id, copy_tasks = self.run_copy_tasks.call_args[0]
        self.assertEqual(workspace_id, self.workspace.id)
        self.assertEqual(copy_tasks, [])

    def test_import_into_a_missing_workspace_is_a_404(self):
        self.assertEqual(
            self.post("/workspace/999/import", json={}, user=self.owner).status_code, 404
        )
