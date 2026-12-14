"""Behaviours the clients depend on, as the Flask application had them.

The v2dev replays (``tests/v2dev``) check these on recorded traffic; these
tests pin each one down on its own, so a regression names its cause.
"""

import datetime

from workspaces import models
from workspaces.services.osbrepository_adapters.biomodelsadapter import BiomodelsAdapter, BiomodelsException
from workspaces.tests.config import cloudharness_config
from workspaces.tests.utils import ADMIN_KC_ID, ApiTestCase, make_repository, make_user, make_workspace
from workspaces.tests.workflows import captured_workflows

OWNER = "owner-kc-id"
OTHER = "other-kc-id"


class SerializationTest(ApiTestCase):
    def test_timestamps_are_utc_with_a_z(self):
        # connexion appended "Z" to the naive UTC timestamps; without it the
        # portal's `new Date(...)` reads them as local time.
        make_workspace(
            publicable=True,
            timestamp_created=datetime.datetime(2026, 12, 3, 11, 22, 43, 194494),
            timestamp_updated=datetime.datetime(2026, 12, 3, 11, 22, 43),
        )
        workspace = self.get("/workspace").json()["workspaces"][0]
        self.assertEqual(workspace["timestamp_created"], "2026-12-03T11:22:43.194494Z")
        self.assertEqual(workspace["timestamp_updated"], "2026-12-03T11:22:43Z")

    def test_timestamps_stay_dates_in_the_contract(self):
        from workspaces.api import api

        schema = api.get_openapi_schema()["components"]["schemas"]["Workspace"]["properties"]
        self.assertIn({"format": "date-time", "type": "string"}, schema["timestamp_created"]["anyOf"])

    def test_tags_keep_the_order_they_were_attached_in(self):
        repository = make_repository()
        for name in ("zeta", "alpha", "mid"):
            models.OSBRepositoryTag.objects.create(osbrepository=repository, tag=models.Tag.objects.create(tag=name))
        tags = self.get("/osbrepository").json()["osbrepositories"][0]["tags"]
        self.assertEqual([t["tag"] for t in tags], ["zeta", "alpha", "mid"])


class PaginationTest(ApiTestCase):
    def test_an_empty_result_has_no_pages(self):
        body = self.get("/workspace").json()
        self.assertEqual(body["pagination"], {"current_page": 1, "number_of_pages": 0, "total": 0})

    def test_pages_outside_the_result_are_404s(self):
        make_workspace(publicable=True)
        for params in ({"page": 2}, {"page": 0}, {"per_page": -1}):
            with self.subTest(params):
                response = self.get("/workspace", **params)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.json()["title"], "Not Found")

    def test_a_page_size_of_zero_lists_nothing(self):
        make_workspace(publicable=True)
        body = self.get("/workspace", per_page=0).json()
        self.assertEqual(body["workspaces"], [])
        self.assertEqual(body["pagination"], {"current_page": 1, "number_of_pages": 0, "total": 1})


class RequestValidationTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user(OWNER)

    def test_a_body_that_breaks_the_contract_is_a_400(self):
        # connexion answered 400; ninja's own default would be 422.
        response = self.post("/workspace", json={"description": "no name"}, user=self.owner)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response["Content-Type"], "application/problem+json")
        self.assertIn("name", response.json()["detail"])

    def test_a_missing_query_parameter_is_a_400(self):
        response = self.get("/osbrepository/info", repository_type="github")
        self.assertEqual(response.status_code, 400)

    def test_a_missing_token_is_a_problem_document(self):
        response = self.post("/workspace", json={"name": "x", "description": "x"})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "No authorization token provided")


class VisibilityTest(ApiTestCase):
    def test_asking_for_private_workspaces_shows_only_your_own(self):
        # Flask compared the column with the string "false", skipped the
        # visibility filter and listed every private workspace, to anyone.
        owner = make_user(OWNER)
        make_workspace(user_id=OWNER, name="mine")
        make_workspace(user_id=OTHER, name="theirs")
        self.assertEqual(self.get("/workspace", q="publicable=false").json()["workspaces"], [])
        names = [w["name"] for w in self.get("/workspace", q="publicable=false", user=owner).json()["workspaces"]]
        self.assertEqual(names, ["mine"])


class ImportPermissionTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user(OWNER)
        self.other = make_user(OTHER)
        self.workspace = make_workspace(user_id=OWNER, publicable=True)

    def test_only_who_may_edit_a_workspace_imports_into_it(self):
        path = f"/workspace/{self.workspace.id}/import"
        self.assertEqual(self.post(path, json={}, user=self.other).status_code, 401)
        self.assertEqual(self.post(path, json={}, user=self.owner).status_code, 200)
        self.administrators = (ADMIN_KC_ID,)
        self.assertEqual(self.post(path, json={}, user=make_user(ADMIN_KC_ID)).status_code, 200)


class RefreshWorkflowTest(ApiTestCase):
    stub_workflows = False

    def test_a_refresh_submits_the_scan_alone(self):
        # Flask submitted an empty first step group, which Argo rejects.
        owner = make_user(OWNER)
        workspace = make_workspace(user_id=OWNER)
        with cloudharness_config(), captured_workflows() as submitted:
            response = self.post(f"/workspace/{workspace.id}/import", json={}, user=owner)
        self.assertEqual(response.status_code, 200)
        spec = submitted[0]["spec"]
        steps = next(t for t in spec["templates"] if t["name"] == spec["entrypoint"])["steps"]
        self.assertEqual(len(steps), 1)
        self.assertEqual([s["template"][: len("workspaces-scan-workspace")] for s in steps[0]],
                         ["workspaces-scan-workspace"])


class AdminCountsTest(ApiTestCase):
    def test_counts_per_user_for_administrators_only(self):
        make_workspace(user_id=OWNER)
        make_workspace(user_id=OWNER)
        make_workspace(user_id=OTHER)
        make_repository(user_id=OTHER)
        make_workspace(user_id=None)

        self.assertEqual(self.get("/user-resource-counts").status_code, 401)
        self.assertEqual(self.get("/user-resource-counts", user=make_user(OWNER)).status_code, 401)

        self.administrators = (ADMIN_KC_ID,)
        response = self.get("/user-resource-counts", user=make_user(ADMIN_KC_ID))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {OWNER: {"workspaces": 2, "repositories": 0}, OTHER: {"workspaces": 1, "repositories": 1}},
        )


class BiomodelsUrlTest(ApiTestCase):
    def test_both_biomodels_addresses_name_the_model(self):
        for uri in (
            "https://www.ebi.ac.uk/biomodels/BIOMD0000001103",
            "https://www.biomodels.org/BIOMD0000001103/",
            "https://biomodels.org/BIOMD0000001103",
        ):
            with self.subTest(uri):
                adapter = BiomodelsAdapter(osbrepository=None, uri=uri)
                self.assertEqual(adapter.model_id, "BIOMD0000001103")
                self.assertEqual(adapter.api_url, "https://www.biomodels.org")

    def test_other_addresses_are_refused(self):
        with self.assertRaises(BiomodelsException):
            BiomodelsAdapter(osbrepository=None, uri="https://github.com/OpenSourceBrain/OSBv2")
