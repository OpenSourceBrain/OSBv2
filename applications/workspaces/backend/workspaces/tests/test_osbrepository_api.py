from unittest import mock

from workspaces import models
from workspaces.schema import RepositoryInfo, RepositoryResourceNode, ResourceOrigin
from workspaces.tests.config import mounted_secrets
from workspaces.tests.utils import ApiTestCase, make_repository, make_user

OWNER = "owner-kc-id"
OTHER = "other-kc-id"


def fake_adapter():
    adapter = mock.MagicMock()
    adapter.get_base_uri.return_value = "https://github.com/OpenSourceBrain/OSBv2"
    adapter.get_contexts.return_value = ["main", "develop"]
    adapter.get_description.side_effect = lambda context: f"README of {context}"
    adapter.get_resources.side_effect = lambda context: RepositoryResourceNode(
        resource=ResourceOrigin(name="/", path=f"/{context}"), children=[]
    )
    adapter.get_info.return_value = RepositoryInfo(
        name="OSBv2", contexts=["main"], tags=["neuroscience"], summary=""
    )
    return adapter


class OSBRepositoryReadTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.adapter = fake_adapter()
        self.get_adapter = self._patch(
            "workspaces.services.osbrepository_adapters.get_repository_adapter",
            return_value=self.adapter,
        )
        self.repository = make_repository(default_context="main")

    def auth_tokens(self):
        """The auth_token values the adapters were built with."""
        return {call.kwargs.get("auth_token") for call in self.get_adapter.call_args_list}

    def test_listing_is_public(self):
        response = self.get("/osbrepository")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["pagination"]["total"], 1)
        self.assertEqual(
            body["osbrepositories"][0]["content_types_list"], ["modeling"]
        )

    def test_types_filter(self):
        make_repository(name="Experimental one", content_types="experimental")
        response = self.get("/osbrepository", types="experimental")
        names = [r["name"] for r in response.json()["osbrepositories"]]
        self.assertEqual(names, ["Experimental one"])

    def test_user_id_filter(self):
        make_repository(name="Someone else's", user_id=OTHER)
        response = self.get("/osbrepository", user_id=OTHER)
        names = [r["name"] for r in response.json()["osbrepositories"]]
        self.assertEqual(names, ["Someone else's"])

    def test_read_is_enriched_from_the_provider(self):
        response = self.get(f"/osbrepository/{self.repository.id}")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["contexts"], ["main", "develop"])
        self.assertEqual(body["description"], "README of main")
        self.assertEqual(body["context_resources"]["resource"]["path"], "/main")

    def test_read_honours_the_requested_context(self):
        response = self.get(f"/osbrepository/{self.repository.id}", context="develop")
        self.assertEqual(response.json()["description"], "README of develop")

    # -- the credentials passed to the adapter (api/credentials.py) --------------

    def test_the_callers_github_token_is_passed_to_the_adapter(self):
        with mounted_secrets({"github-token": "deployment-token"}):
            self.get(f"/osbrepository/{self.repository.id}", COOKIES={"github-token": "caller-token"})
        self.assertEqual(self.auth_tokens(), {"caller-token"})

    def test_without_one_the_deployments_github_token_is_passed(self):
        with mounted_secrets({"github-token": "deployment-token"}):
            self.get(f"/osbrepository/{self.repository.id}")
        self.assertEqual(self.auth_tokens(), {"deployment-token"})

    def test_info_and_description_pass_it_too(self):
        cookies = {"github-token": "caller-token"}
        uri = "https://github.com/OpenSourceBrain/OSBv2"
        self.get("/osbrepository/info", uri=uri, repository_type="github", COOKIES=cookies)
        self.get("/osbrepository/description", uri=uri, repository_type="github", context="main", COOKIES=cookies)
        self.assertEqual(self.auth_tokens(), {"caller-token"})

    def test_a_dandi_repository_is_read_with_no_token(self):
        repository = make_repository(
            name="Allen", repository_type="dandi", uri="https://dandiarchive.org/dandiset/000029"
        )
        with mounted_secrets({"github-token": "deployment-token", "dandi-api-key": "deployment-key"}):
            self.get(f"/osbrepository/{repository.id}", COOKIES={"github-token": "t", "dandi-api-key": "k"})
        self.assertEqual(self.auth_tokens(), {None})

    def test_missing_repository_is_a_404(self):
        self.assertEqual(self.get("/osbrepository/999").status_code, 404)

    def test_info_is_public(self):
        response = self.get(
            "/osbrepository/info",
            uri="https://github.com/OpenSourceBrain/OSBv2",
            repository_type="github",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["name"], "OSBv2")

    def test_description_uses_the_requested_context(self):
        # The Flask app ignored this parameter and always described contexts[0].
        response = self.get(
            "/osbrepository/description",
            uri="https://github.com/OpenSourceBrain/OSBv2",
            repository_type="github",
            context="develop",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), "README of develop")


class OSBRepositoryWriteTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user(OWNER)
        self.other = make_user(OTHER)

    def payload(self, **kwargs):
        body = {
            "name": "Repo One",
            "repository_type": "github",
            "content_types": "modeling",
            "uri": "https://github.com/OpenSourceBrain/OSBv2",
        }
        body.update(kwargs)
        return body

    def test_create_requires_authentication(self):
        self.assertEqual(
            self.post("/osbrepository", json=self.payload()).status_code, 401
        )

    def test_create_sets_the_owner(self):
        response = self.post("/osbrepository", json=self.payload(), user=self.owner)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["user_id"], OWNER)

    def test_create_in_another_users_name_is_forbidden(self):
        response = self.post("/osbrepository", json=self.payload(user_id=OTHER), user=self.owner)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(models.OSBRepository.objects.filter(user_id=OTHER).exists())

    def test_content_types_list_is_folded_into_the_string_column(self):
        response = self.post(
            "/osbrepository",
            json=self.payload(content_types_list=["experimental", "modeling"]),
            user=self.owner,
        )
        self.assertEqual(response.json()["content_types"], "experimental,modeling")

    def test_create_without_content_types_list_is_accepted(self):
        # The Flask app raised a KeyError (500) when the list was absent.
        response = self.post("/osbrepository", json=self.payload(), user=self.owner)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["content_types"], "modeling")

    def test_only_the_owner_may_update(self):
        repository = make_repository(user_id=OWNER)
        path = f"/osbrepository/{repository.id}"
        self.assertEqual(
            self.put(path, json=self.payload(name="Renamed"), user=self.other).status_code,
            401,
        )
        self.assertEqual(
            self.put(path, json=self.payload(name="Renamed"), user=self.owner).status_code,
            200,
        )

    def test_only_the_owner_may_delete(self):
        repository = make_repository(user_id=OWNER)
        path = f"/osbrepository/{repository.id}"
        self.assertEqual(self.delete(path, user=self.other).status_code, 401)
        self.assertEqual(self.delete(path, user=self.owner).status_code, 204)
        self.assertFalse(models.OSBRepository.objects.exists())
