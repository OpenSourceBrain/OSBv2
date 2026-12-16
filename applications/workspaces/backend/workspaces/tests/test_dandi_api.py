"""``POST /dandi/get_upload_urls`` and ``POST /dandi/validate_upload``.

DANDI and S3 are mocked at the HTTP level, so the calls OSB makes to them are
checked as well as what it answers. The caller's token decodes to claims the
tests choose, and the stored credentials' keys are mounted secrets, as in a deployment.
"""

import json
import logging
import os
import unittest
import uuid
from unittest import mock

from cloudharness.middleware import set_authentication_token
from django.test import SimpleTestCase

from workspaces.services import auth
from workspaces.services.osbrepository_adapters.dandi.filenames import secure_filename
from workspaces.tests.config import mounted_secrets, workspaces_config
from workspaces.tests.utils import ApiTestCase, make_user

try:
    import responses
except ImportError:  # the test dependencies are not installed in the app image
    responses = None

SUB = "11111111-2222-3333-4444-555555555555"
API = "https://api.sandbox.dandiarchive.org/api"
ETAG = "0123456789abcdef0123456789abcdef-2"
UPLOAD_ID = "0b5c3a5e-6f8e-4a0e-9d6a-2a9a6c1f2b3c"
BLOB_ID = "7d3c6b1e-1a2b-4c3d-8e9f-0a1b2c3d4e5f"
ASSET_ID = "a5b4c3d2-1e0f-4a9b-8c7d-6e5f4a3b2c1d"

UPLOAD_CLIENT = "upload-client"
# The stored credentials' key, and a caller's own.
DANDI_KEY = "0123456789abcdef0123456789abcdef01234567"
OTHER_KEY = "1111111111abcdef0123456789abcdef01234567"
# A secret no request may reach: its name is what naive code would build from username "github-token".
DECOY_KEY = "2222222222abcdef0123456789abcdef01234567"
OWN_KEY = "fedcba9876543210fedcba9876543210fedcba98"

# Stored credentials whose keys belong to the sandbox, where the uploads below go.
ADAPTERS = {
    "dandi": {
        "uploads": {
            "credentials": {
                "key-holder": {"clients": [UPLOAD_CLIENT], "instance": "dandi-sandbox"},
                "other-holder": {"clients": ["other-client"], "instance": "dandi-sandbox"},
            }
        }
    }
}


def urls_request(**overrides):
    body = {
        "instance": "dandi-sandbox",
        "dandiset_id": "000123",
        "filename": "session one.nwb",
        "size": 2048,
        "dandi_etag": ETAG,
    }
    body.update(overrides)
    return body


def validate_request(**overrides):
    body = {
        "instance": "dandi-sandbox",
        "dandiset_id": "000123",
        "path": f"{SUB}/{uuid.uuid4()}/session_one.nwb",
        "upload_id": UPLOAD_ID,
        "parts": [
            {"part_number": 1, "size": 1024, "etag": "e1"},
            {"part_number": 2, "size": 1024, "etag": "e2"},
        ],
    }
    body.update(overrides)
    return body


class DandiApiTestCase(ApiTestCase):
    """A deployment whose ``adapters.dandi`` are ``adapters``, with its key mounted."""

    adapters = ADAPTERS

    def setUp(self):
        super().setUp()
        self.user = make_user(SUB)

        config = workspaces_config(adapters=self.adapters)
        config.__enter__()
        self.addCleanup(config.__exit__, None, None, None)

        # The claims of the caller's verified token (the test client runs no
        # middleware, so there is no token to decode; see TokenClaimsTest).
        self.claims = {"sub": SUB, "azp": UPLOAD_CLIENT}
        self._patch("workspaces.services.auth.keycloak_token_claims", side_effect=lambda: self.claims)

        secrets = mounted_secrets({
            "dandi-api-key-key-holder": DANDI_KEY,
            "dandi-api-key-other-holder": OTHER_KEY,
            "dandi-api-key-github-token": DECOY_KEY,
        })
        self.secrets_dir = secrets.__enter__()
        self.addCleanup(secrets.__exit__, None, None, None)
        # The caller's cookies (none by default).
        self.cookies = {}

        self.http = responses.RequestsMock(assert_all_requests_are_fired=True)
        self.http.start()
        self.addCleanup(self.http.stop)
        self.addCleanup(self.http.reset)

    def call(self, path, body, user=True):
        return self.post(path, json=body, user=self.user if user else None, COOKIES=self.cookies)

    def initialized(self, **kwargs):
        self.http.post(f"{API}/uploads/initialize/", **(kwargs or {"json": {"upload_id": UPLOAD_ID, "parts": []}}))

    def send_own_key(self):
        self.cookies = {"dandi-api-key": OWN_KEY}

    def signed_with(self):
        return self.http.calls[0].request.headers["Authorization"]


@unittest.skipIf(responses is None, "the `responses` package is not installed")
class DandiApiTest(DandiApiTestCase):
    # -- get_upload_urls ---------------------------------------------------

    def test_upload_urls_are_reserved_under_the_callers_id(self):
        self.http.post(
            f"{API}/uploads/initialize/",
            json={
                "upload_id": UPLOAD_ID,
                "parts": [
                    {"part_number": 1, "size": 1024, "upload_url": "https://s3/1"},
                    {"part_number": 2, "size": 1024, "upload_url": "https://s3/2"},
                ],
            },
        )
        response = self.call("/dandi/get_upload_urls", urls_request())
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()

        owner, folder, filename = body["path"].split("/")
        self.assertEqual(owner, SUB)
        uuid.UUID(folder)
        self.assertEqual(filename, "session_one.nwb")
        self.assertEqual(body["upload_id"], UPLOAD_ID)
        self.assertEqual([p["url"] for p in body["parts"]], ["https://s3/1", "https://s3/2"])

        sent = self.http.calls[0].request
        # Signed with the stored credentials' key, with no call to Keycloak.
        self.assertEqual(sent.headers["Authorization"], f"token {DANDI_KEY}")
        self.auth_client.get_user.assert_not_called()
        self.assertEqual(
            json.loads(sent.body),
            {"contentSize": 2048, "dandiset": "000123", "digest": {"algorithm": "dandi:dandi-etag", "value": ETAG}},
        )
        # The key never leaves OSB.
        self.assertNotIn(DANDI_KEY, response.content.decode())

    # -- which stored credentials ---------------------------------------------

    def test_username_names_the_stored_credentials(self):
        self.initialized()
        response = self.call("/dandi/get_upload_urls", urls_request(username="key-holder"))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.signed_with(), f"token {DANDI_KEY}")

    def test_without_username_the_clients_only_credentials_are_used(self):
        self.initialized()
        self.assertEqual(self.call("/dandi/get_upload_urls", urls_request()).status_code, 200)
        self.assertEqual(self.signed_with(), f"token {DANDI_KEY}")

    def test_credentials_lent_to_another_client_get_the_same_403_as_unknown_ones(self):
        self.http.assert_all_requests_are_fired = False
        messages = []
        for name in ("other-holder", "nobody"):
            with self.subTest(username=name):
                response = self.call("/dandi/get_upload_urls", urls_request(username=name))
                self.assertEqual(response.status_code, 403)
                messages.append(response.json().replace(name, "<name>"))
        self.assertEqual(messages[0], messages[1])
        self.assertEqual(len(self.http.calls), 0)

    def test_a_name_is_only_looked_up_never_built_into_a_secret_name(self):
        self.http.assert_all_requests_are_fired = False
        for name in ("github-token", "../django-secret-key", "key-holder/../other-holder", "KEY-HOLDER"):
            for path, body in (
                ("/dandi/get_upload_urls", urls_request(username=name)),
                ("/dandi/validate_upload", validate_request(username=name)),
            ):
                with self.subTest(username=name, path=path):
                    response = self.call(path, body)
                    self.assertEqual(response.status_code, 403)
                    self.assertIn("No DANDI credentials named", response.json())
        self.assertEqual(len(self.http.calls), 0)

    def test_a_client_lent_several_must_name_one(self):
        self.http.assert_all_requests_are_fired = False
        both = {"clients": [UPLOAD_CLIENT], "instance": "dandi-sandbox"}
        config = workspaces_config(adapters={"dandi": {"uploads": {"credentials": {"key-holder": both, "other-holder": both}}}})
        config.__enter__()
        self.addCleanup(config.__exit__, None, None, None)
        response = self.call("/dandi/get_upload_urls", urls_request())
        self.assertEqual(response.status_code, 400)
        self.assertIn("username must name the DANDI credentials to use", response.json())
        self.initialized()
        self.assertEqual(self.call("/dandi/get_upload_urls", urls_request(username="other-holder")).status_code, 200)
        self.assertEqual(self.signed_with(), f"token {OTHER_KEY}")

    def test_an_invalid_configured_name_is_left_out(self):
        self.http.assert_all_requests_are_fired = False
        config = workspaces_config(adapters={"dandi": {"uploads": {"credentials": {
            "Key_Holder": {"clients": [UPLOAD_CLIENT], "instance": "dandi-sandbox"},
        }}}})
        config.__enter__()
        self.addCleanup(config.__exit__, None, None, None)
        with self.assertLogs(level="ERROR") as logs:
            response = self.call("/dandi/get_upload_urls", urls_request(username="Key_Holder"))
        self.assertEqual(response.status_code, 403)
        self.assertIn("'Key_Holder' is not a valid name", "\n".join(logs.output))

    def test_content_already_in_the_archive_needs_no_upload(self):
        self.http.post(f"{API}/uploads/initialize/", status=409, json={"detail": "exists"})
        self.http.post(f"{API}/blobs/digest/", json={"blob_id": BLOB_ID})
        response = self.call("/dandi/get_upload_urls", urls_request())
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["parts"], [])
        self.assertEqual(response.json()["blob_id"], BLOB_ID)
        self.assertIsNone(response.json()["upload_id"])

    def test_file_names_cannot_escape_the_callers_folder(self):
        self.assertEqual(secure_filename("../../etc/passwd"), "etc_passwd")
        self.assertEqual(secure_filename("a@b c.nwb"), "ab_c.nwb")
        self.assertEqual(secure_filename("übung.nwb"), "ubung.nwb")
        self.assertEqual(secure_filename("../.."), "")

        self.initialized()
        response = self.call("/dandi/get_upload_urls", urls_request(filename="../../.."))
        self.assertEqual(response.json()["path"].split("/")[0], SUB)
        self.assertEqual(response.json()["path"].split("/")[2], "unnamed")

    def test_invalid_requests_are_400s(self):
        self.http.assert_all_requests_are_fired = False
        cases = {
            "unknown instance": urls_request(instance="linc"),
            "dandiset id": urls_request(dandiset_id="12345"),
            "missing size": {k: v for k, v in urls_request().items() if k != "size"},
        }
        for case, body in cases.items():
            with self.subTest(case):
                self.assertEqual(self.call("/dandi/get_upload_urls", body).status_code, 400)

    def test_a_dandi_failure_is_a_502(self):
        self.http.post(f"{API}/uploads/initialize/", status=400, json={"detail": "dandiset not found"})
        response = self.call("/dandi/get_upload_urls", urls_request())
        self.assertEqual(response.status_code, 502)
        self.assertIn("dandiset not found", response.json())

    # -- who may upload ------------------------------------------------------

    def test_a_token_is_required(self):
        self.http.assert_all_requests_are_fired = False
        self.assertEqual(self.call("/dandi/get_upload_urls", urls_request(), user=False).status_code, 401)
        self.assertEqual(self.call("/dandi/validate_upload", validate_request(), user=False).status_code, 401)

    def test_a_token_of_another_client_is_refused_before_any_key_is_read(self):
        self.http.assert_all_requests_are_fired = False
        for azp in ("web-client", None):
            self.claims = {"sub": SUB, "azp": azp}
            for path, body in (("/dandi/get_upload_urls", urls_request()), ("/dandi/validate_upload", validate_request())):
                with self.subTest(azp=azp, path=path):
                    self.assertEqual(self.call(path, body).status_code, 403)
        self.assertEqual(len(self.http.calls), 0)

    def test_a_caller_known_only_from_the_gatekeeper_cookie_is_refused(self):
        # No verifiable token, so no `sub` or `azp`: the identity comes from request.user alone.
        self.http.assert_all_requests_are_fired = False
        self.claims = None
        self.assertEqual(self.call("/dandi/get_upload_urls", urls_request()).status_code, 403)
        self.send_own_key()
        self.assertEqual(self.call("/dandi/get_upload_urls", urls_request()).status_code, 403)
        self.assertEqual(len(self.http.calls), 0)

    # -- the caller's own key ----------------------------------------------

    def test_any_signed_in_caller_may_upload_with_its_own_key(self):
        self.claims = {"sub": SUB, "azp": "web-client"}
        self.send_own_key()
        self.initialized()
        response = self.call("/dandi/get_upload_urls", urls_request())
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["path"].split("/")[0], SUB)
        self.assertEqual(self.signed_with(), f"token {OWN_KEY}")
        self.assertNotIn(OWN_KEY, response.content.decode())

    def test_an_upload_client_sending_its_own_key_uploads_with_it(self):
        self.send_own_key()
        self.initialized()
        self.assertEqual(self.call("/dandi/get_upload_urls", urls_request()).status_code, 200)
        self.assertEqual(self.signed_with(), f"token {OWN_KEY}")

    def test_an_own_key_may_go_to_any_dandi_deployment(self):
        self.send_own_key()
        self.http.post("https://api.dandiarchive.org/api/uploads/initialize/", json={"upload_id": UPLOAD_ID, "parts": []})
        response = self.call("/dandi/get_upload_urls", urls_request(instance="dandi"))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.signed_with(), f"token {OWN_KEY}")

    def test_an_own_key_dandi_refuses_is_the_callers_403(self):
        self.send_own_key()
        self.initialized(status=401, json={"detail": "Invalid token."})
        # The caller's to fix, not ours: nothing about it is logged as an error.
        with self.assertLogs(level="ERROR") as logs:  # cloudharness.log is the root logger
            response = self.call("/dandi/get_upload_urls", urls_request())
            logging.error("end of the request")  # assertLogs fails on a block that logs nothing
        self.assertFalse([line for line in logs.output if "DANDI" in line], logs.output)
        self.assertEqual(response.status_code, 403)
        self.assertIn("dandi-api-key cookie", response.json())
        self.assertNotIn(OWN_KEY, response.content.decode())

    # -- the stored key ---------------------------------------------------------

    def assertUnavailable(self):
        """A 503, and what it logged (the cause, never the key)."""
        with self.assertLogs(level="ERROR") as logs:  # cloudharness.log is the root logger
            response = self.call("/dandi/get_upload_urls", urls_request())
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), "DANDI uploads are not available right now")
        self.assertNotIn(DANDI_KEY, response.content.decode())
        logged = "\n".join(logs.output)
        self.assertIn("DANDI uploads unavailable", logged)
        self.assertNotIn(DANDI_KEY, logged)
        return logged

    def test_a_missing_key_is_unavailable(self):
        self.http.assert_all_requests_are_fired = False
        os.remove(os.path.join(self.secrets_dir, "dandi-api-key-key-holder"))
        self.assertIn("workspaces secret dandi-api-key-key-holder is not mounted", self.assertUnavailable())

    def test_an_empty_key_is_unavailable(self):
        self.http.assert_all_requests_are_fired = False
        with open(os.path.join(self.secrets_dir, "dandi-api-key-key-holder"), "w") as handle:
            handle.write("\n")
        self.assertIn("workspaces secret dandi-api-key-key-holder is empty", self.assertUnavailable())

    def test_the_stored_key_goes_to_its_own_dandi_deployment_alone(self):
        self.http.assert_all_requests_are_fired = False
        for path, body in (
            ("/dandi/get_upload_urls", urls_request(instance="ember-dandi")),
            ("/dandi/validate_upload", validate_request(instance="ember-dandi")),
        ):
            with self.subTest(path=path):
                response = self.call(path, body)
                self.assertEqual(response.status_code, 403)
                self.assertIn("only for uploads to dandi-sandbox", response.json())
        self.assertEqual(len(self.http.calls), 0)

    def test_without_the_keys_deployment_uploads_with_it_are_unavailable(self):
        self.http.assert_all_requests_are_fired = False
        config = workspaces_config(adapters={"dandi": {"uploads": {"credentials": {"key-holder": {"clients": [UPLOAD_CLIENT]}}}}})
        config.__enter__()
        self.addCleanup(config.__exit__, None, None, None)
        self.assertIn("adapters.dandi.uploads.credentials.key-holder.instance is ''", self.assertUnavailable())
        self.assertEqual(len(self.http.calls), 0)

    def test_a_key_dandi_refuses_is_unavailable(self):
        # What a deployment whose key was never set gets: CloudHarness filled the secret with random characters.
        self.initialized(status=401, json={"detail": "Invalid token."})
        self.assertIn("DANDI refused the workspaces secret dandi-api-key-key-holder", self.assertUnavailable())

    # -- validate_upload ---------------------------------------------------

    def asset_registered(self, path):
        self.http.post(
            f"{API}/dandisets/000123/versions/draft/assets/",
            json={"asset_id": ASSET_ID, "path": path},
        )

    def test_an_upload_is_completed_validated_and_registered(self):
        body = validate_request(username="key-holder")
        self.http.post(
            f"{API}/uploads/{UPLOAD_ID}/complete/",
            json={"complete_url": "https://s3/complete", "body": "<xml/>"},
        )
        self.http.post("https://s3/complete", body="")
        self.http.post(f"{API}/uploads/{UPLOAD_ID}/validate/", json={"blob_id": BLOB_ID})
        self.asset_registered(body["path"])

        response = self.call("/dandi/validate_upload", body)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(
            response.json(),
            {
                "asset_id": ASSET_ID,
                "asset_path": body["path"],
                "dandiset_id": "000123",
                "download_url": f"{API}/assets/{ASSET_ID}/download/",
            },
        )
        completion = json.loads(self.http.calls[0].request.body)
        self.assertEqual([p["part_number"] for p in completion["parts"]], [1, 2])
        self.assertEqual(self.http.calls[0].request.headers["Authorization"], f"token {DANDI_KEY}")
        registration = json.loads(self.http.calls[3].request.body)
        self.assertEqual(registration["blob_id"], BLOB_ID)
        self.assertEqual(registration["metadata"]["path"], body["path"])

    def test_content_already_in_the_archive_is_only_registered(self):
        body = validate_request(blob_id=BLOB_ID, upload_id=None, parts=None)
        self.asset_registered(body["path"])
        response = self.call("/dandi/validate_upload", body)
        self.assertEqual(response.status_code, 201, response.content)

    def test_a_registered_asset_is_reused_on_retry(self):
        body = validate_request(blob_id=BLOB_ID, upload_id=None, parts=None)
        self.http.post(f"{API}/dandisets/000123/versions/draft/assets/", status=409, json={})
        self.http.get(
            f"{API}/dandisets/000123/versions/draft/assets/",
            json={"results": [{"asset_id": ASSET_ID, "path": body["path"]}]},
        )
        response = self.call("/dandi/validate_upload", body)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["asset_id"], ASSET_ID)

    def test_only_the_callers_own_paths_can_be_registered(self):
        self.http.assert_all_requests_are_fired = False
        for path in ("someone-else/x/a.nwb", f"{SUB}/a.nwb", f"{SUB}/x/y/a.nwb"):
            with self.subTest(path):
                response = self.call("/dandi/validate_upload", validate_request(path=path))
                self.assertEqual(response.status_code, 403)

    def test_parts_must_all_be_there(self):
        self.http.assert_all_requests_are_fired = False
        cases = {
            "no parts": validate_request(parts=None),
            "no upload id": validate_request(upload_id=None),
            "a part missing": validate_request(parts=[{"part_number": 1}, {"part_number": 3}]),
            "upload id not a uuid": validate_request(upload_id="not-a-uuid"),
        }
        for case, body in cases.items():
            with self.subTest(case):
                self.assertEqual(self.call("/dandi/validate_upload", body).status_code, 400)


@unittest.skipIf(responses is None, "the `responses` package is not installed")
class DandiUploadsNotConfiguredTest(DandiApiTestCase):
    """The default: no stored credentials."""

    adapters = {"dandi": {"uploads": {"credentials": {}}}}

    def test_no_stored_key_is_lent(self):
        self.http.assert_all_requests_are_fired = False
        self.assertEqual(self.call("/dandi/get_upload_urls", urls_request()).status_code, 403)
        self.assertEqual(len(self.http.calls), 0)

    def test_a_caller_may_still_upload_with_its_own_key(self):
        self.send_own_key()
        self.initialized()
        self.assertEqual(self.call("/dandi/get_upload_urls", urls_request()).status_code, 200)
        self.assertEqual(self.signed_with(), f"token {OWN_KEY}")


@unittest.skipIf(responses is None, "the `responses` package is not installed")
class MiddlewareStackTest(DandiApiTestCase):
    """Through Django's whole middleware stack, as deployed: the API test client runs none of it."""

    def setUp(self):
        super().setUp()
        self.claims = {"sub": SUB, "azp": "web-client"}  # the portal's: no stored credentials are lent to it
        self._patch("workspaces.services.auth.AuthClient.decode_token", return_value=self.claims)
        # The CloudHarness middleware keeps the request's token for the thread: leave none to the next test.
        self.addCleanup(set_authentication_token, None)

    def post_from(self, sec_fetch_site):
        self.client.cookies["dandi-api-key"] = OWN_KEY
        return self.client.post(
            "/api/dandi/get_upload_urls",
            data=json.dumps(urls_request()),
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer abc.def.ghi",
            HTTP_SEC_FETCH_SITE=sec_fetch_site,
        )

    def test_the_portals_own_request_uploads_with_the_callers_key(self):
        self.initialized()
        response = self.post_from("same-origin")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.signed_with(), f"token {OWN_KEY}")

    def test_a_page_of_another_site_or_subdomain_cannot_use_the_cookie(self):
        self.http.assert_all_requests_are_fired = False
        for site in ("cross-site", "same-site"):
            with self.subTest(sec_fetch_site=site):
                self.assertEqual(self.post_from(site).status_code, 403)
        self.assertEqual(len(self.http.calls), 0)


class TokenClaimsTest(SimpleTestCase):
    """auth.keycloak_token_claims: what the upload gate reads ``azp`` from."""

    def claims(self, header, decoded=None, error=None):
        with mock.patch.object(auth, "get_authentication_token", return_value=header), \
                mock.patch.object(auth.AuthClient, "decode_token", side_effect=error, return_value=decoded) as decode:
            return auth.keycloak_token_claims(), decode

    def test_the_verified_claims_of_the_bearer_token(self):
        claims, decode = self.claims("Bearer abc.def.ghi", decoded={"sub": SUB, "azp": UPLOAD_CLIENT})
        self.assertEqual(claims, {"sub": SUB, "azp": UPLOAD_CLIENT})
        decode.assert_called_once_with("abc.def.ghi")

    def test_none_without_a_valid_token(self):
        self.assertIsNone(self.claims(None)[0])
        self.assertIsNone(self.claims("Bearer forged", error=Exception("Signature verification failed"))[0])
