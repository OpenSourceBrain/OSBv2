"""``POST /dandi/get_upload_urls`` and ``POST /dandi/validate_upload``.

DANDI and S3 are mocked at the HTTP level, so the calls OSB makes to them are
checked as well as what it answers.
"""

import json
import unittest
import uuid

from cloudharness.auth import UserNotFound

from workspaces.services.dandi.filenames import secure_filename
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


def urls_request(**overrides):
    body = {
        "instance": "dandi-sandbox",
        "username": "uploader",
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
        "username": "uploader",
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


@unittest.skipIf(responses is None, "the `responses` package is not installed")
class DandiApiTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user(SUB)

        def get_user(username, *args, **kwargs):
            if username == "uploader":
                return {"id": "uploader-id", "attributes": {"DANDI_API_KEY": ["  dandi-key  "]}}
            if username == "keyless":
                return {"id": "keyless-id", "attributes": {}}
            raise UserNotFound(username)

        self.auth_client.get_user.side_effect = get_user
        self.http = responses.RequestsMock(assert_all_requests_are_fired=True)
        self.http.start()
        self.addCleanup(self.http.stop)
        self.addCleanup(self.http.reset)

    def call(self, path, body, user=True):
        return self.post(path, json=body, user=self.user if user else None)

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
        self.assertEqual(sent.headers["Authorization"], "token dandi-key")
        self.assertEqual(
            json.loads(sent.body),
            {"contentSize": 2048, "dandiset": "000123", "digest": {"algorithm": "dandi:dandi-etag", "value": ETAG}},
        )
        # The key never leaves OSB.
        self.assertNotIn("dandi-key", response.content.decode())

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

        self.http.post(f"{API}/uploads/initialize/", json={"upload_id": UPLOAD_ID, "parts": []})
        response = self.call("/dandi/get_upload_urls", urls_request(filename="../../.."))
        self.assertEqual(response.json()["path"].split("/")[0], SUB)
        self.assertEqual(response.json()["path"].split("/")[2], "unnamed")

    def test_invalid_requests_are_400s(self):
        self.http.assert_all_requests_are_fired = False
        cases = {
            "unknown instance": urls_request(instance="linc"),
            "dandiset id": urls_request(dandiset_id="12345"),
            "empty username": urls_request(username=""),
            "missing size": {k: v for k, v in urls_request().items() if k != "size"},
        }
        for case, body in cases.items():
            with self.subTest(case):
                self.assertEqual(self.call("/dandi/get_upload_urls", body).status_code, 400)

    def test_a_token_is_required(self):
        self.http.assert_all_requests_are_fired = False
        self.assertEqual(self.call("/dandi/get_upload_urls", urls_request(), user=False).status_code, 401)
        self.assertEqual(self.call("/dandi/validate_upload", validate_request(), user=False).status_code, 401)

    def test_without_a_dandi_key_uploads_are_unavailable(self):
        self.http.assert_all_requests_are_fired = False
        for username in ("keyless", "nobody"):
            with self.subTest(username):
                response = self.call("/dandi/get_upload_urls", urls_request(username=username))
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json(), "DANDI uploads are not available right now")

    def test_a_dandi_failure_is_a_502(self):
        self.http.post(f"{API}/uploads/initialize/", status=400, json={"detail": "dandiset not found"})
        response = self.call("/dandi/get_upload_urls", urls_request())
        self.assertEqual(response.status_code, 502)
        self.assertIn("dandiset not found", response.json())

    # -- validate_upload ---------------------------------------------------

    def asset_registered(self, path):
        self.http.post(
            f"{API}/dandisets/000123/versions/draft/assets/",
            json={"asset_id": ASSET_ID, "path": path},
        )

    def test_an_upload_is_completed_validated_and_registered(self):
        body = validate_request()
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
