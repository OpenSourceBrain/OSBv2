"""Creating, filling, cloning and deleting workspaces, replayed from v2dev.

``recordings/lifecycle.json`` follows what a user does through the portal,
captured from the Flask implementation on v2dev: add a GitHub repository, read
it, create a workspace from it and import files, add a resource by URL, open and
delete resources, edit the workspace, set its thumbnail, clone it, create one
with a resource in its body, run into the validation errors of the notebook run
and DANDI upload endpoints, and delete everything again. For every call that
started an import, the recording also holds the Argo workflow it submitted.

The replay sends the same requests, in order, to the Django application and
holds it to the recorded answers and workflows:

- ids are lined up with the recording before each request that creates objects,
  so ids, paths and volume names compare as they are;
- what happens outside a request is played back from the recording: the
  provider APIs (``recordings/lifecycle.yaml``), the Argo workflows running
  when the workspace was read, and what the scan job reported once an import
  finished;
- where the Flask application was broken, the Django answer is checked against
  what it should be (``DIVERGENCES``), then the database is put back in the
  state the recording continued from.
"""

import json
import re
import shutil
import tempfile
from unittest import mock

from django.db import transaction
from django.test import override_settings

from workspaces import models
from workspaces.services import events
from workspaces.tests.config import cloudharness_config
from workspaces.tests.v2dev.replay import (
    ReplayTestCase,
    align_ids_for,
    align_next_id,
    differences,
    load,
    mask_timestamps,
    no_github_credentials,
    provider_http,
    seed_from_exchanges,
)
from workspaces.tests.workflows import captured_workflows, running_workflow, signature

RECORDING = load("lifecycle")
EXCHANGES = RECORDING["exchanges"]

PROGRESS_RE = re.compile(r"progress (\d+) of (\d+)")


def _by_name(name):
    return next(e for e in EXCHANGES if e["name"] == name)


def _is_problem(body):
    return isinstance(body, dict) and {"type", "title", "status"} <= set(body)


class LifecycleReplayTest(ReplayTestCase):
    recording_name = "lifecycle"
    stub_workflows = False

    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        media = override_settings(MEDIA_ROOT=self.media)
        media.enable()
        self.addCleanup(media.disable)

        config = cloudharness_config()
        config.__enter__()
        self.addCleanup(config.__exit__, None, None, None)

        github = no_github_credentials()
        github.start()
        self.addCleanup(github.stop)

        # The objects the scenario found on the deployment (the caller's other
        # workspaces show up in its listings), but none of the ones it creates.
        created = {
            e["response"]["body"]["id"]
            for e in EXCHANGES
            if e["request"]["method"] in ("POST", "PUT")
            and e["response"]["status"] in (200, 201)
            and isinstance(e["response"]["body"], dict)
            and "id" in e["response"]["body"]
        }
        listings = [e for e in EXCHANGES if e["request"]["path"] in ("/workspace", "/osbrepository")]
        before = []
        for exchange in listings:
            body = json.loads(json.dumps(exchange["response"]["body"]))
            for key in ("workspaces", "osbrepositories"):
                if key in body:
                    body[key] = [item for item in body[key] if item["id"] not in created]
            before.append({**exchange, "response": {**exchange["response"], "body": body}})
        seed_from_exchanges(before)

        self.previous = {}  # the last recorded body per request path
        self.workflows = None

    # ------------------------------------------------------------------
    # the replay
    # ------------------------------------------------------------------

    def test_lifecycle(self):
        with provider_http("lifecycle"), captured_workflows() as submitted:
            self.workflows = submitted
            for index, exchange in enumerate(EXCHANGES):
                with self.subTest(f"{index:02d} {exchange['name']}"):
                    self.step(exchange)

    def step(self, exchange):
        request, recorded = exchange["request"], exchange["response"]
        context = f"{exchange['name']}: {request['method']} {request['path']}?{request['query']}"

        align_ids_for(request["path"], recorded["body"])
        if request["method"] == "GET" and re.fullmatch(r"/workspace/\d+", request["path"]):
            self.play_back_environment(int(request["path"].split("/")[2]), recorded["body"])

        divergence = DIVERGENCES.get(exchange["name"])
        savepoint = transaction.savepoint() if divergence and divergence.get("rollback") else None

        already_submitted = len(self.workflows)
        response = self.replay(exchange)
        submitted = self.workflows[already_submitted:]
        actual = self.body(response)

        if divergence:
            divergence["check"](self, exchange, response, actual, submitted)
            if savepoint is not None:
                transaction.savepoint_rollback(savepoint)
            if divergence.get("realign"):
                divergence["realign"](self, exchange)
        else:
            self.assertEqual(response.status_code, recorded["status"], f"{context}\n{actual}")
            self.check_body(exchange, actual, context)
            self.check_workflows(exchange.get("workflows") or [], submitted, context)

        self.previous[request["path"]] = recorded["body"]

    def check_body(self, exchange, actual, context):
        recorded = exchange["response"]["body"]
        if exchange["response"]["status"] == 204:
            self.assertIsNone(actual, context)
        elif _is_problem(recorded):
            # connexion's own errors: same kind of problem, worded differently.
            self.assertTrue(_is_problem(actual), f"{context}: {actual}")
            self.assertEqual((actual["title"], actual["status"]), (recorded["title"], recorded["status"]), context)
        elif exchange["request"]["path"] == "/user-resource-counts":
            # The deployment's other users are not replayed, the caller is.
            me = RECORDING["me"]
            self.assertEqual(actual.get(me), recorded.get(me), context)
        else:
            actual = without_scan_timestamps(recorded, actual)
            self.assertSameBody(mask_timestamps(recorded, False), mask_timestamps(actual, True), context)

    def check_workflows(self, recorded, submitted, context):
        self.assertEqual(
            len(submitted),
            len(recorded),
            f"{context}: {len(submitted)} workflows submitted, the recording shows {len(recorded)}",
        )
        for expected, actual in zip(recorded, submitted):
            found = differences(signature(expected["spec"]), signature(actual["spec"]))
            self.assertFalse(found, f"{context}: workflow {expected['name']}\n" + "\n".join(found))

    # ------------------------------------------------------------------
    # what happened outside the requests
    # ------------------------------------------------------------------

    def play_back_environment(self, workspace_id, recorded):
        """Before reading a workspace: the workflows running and the scans done by then."""
        if not isinstance(recorded, dict):
            return
        resources = recorded.get("resources") or []

        # Argo: one running workflow per "Refreshing resources" placeholder.
        running = []
        for resource in resources:
            if resource.get("id") == -1 and resource["name"] == "Refreshing resources":
                done, total = PROGRESS_RE.search(resource["origin"]["path"]).groups()
                running.append(running_workflow(workspace_id, progress=f"{done}/{total}"))
        self.workflows.running[:] = running

        # The scan job: once no resource is pending any more, what the import
        # put on the volume is what the workspace lists.
        stored = [r for r in resources if r.get("id", -1) > 0]
        if any(r.get("status") == "p" for r in stored):
            return
        current = set(
            models.WorkspaceResource.objects.filter(workspace_id=workspace_id, status="a").values_list("folder", flat=True)
        )
        if current == {r["path"] for r in stored}:
            return
        new_ids = [r["id"] for r in stored if not models.WorkspaceResource.objects.filter(id=r["id"]).exists()]
        if new_ids:
            align_next_id(models.WorkspaceResource, min(new_ids))
        # The consumer runs in its own thread and starts by closing stale
        # connections; here that would close the test's transaction.
        with mock.patch("django.db.close_old_connections"):
            events.update_workspace_resources(
                message={
                    # The scan task passes the id on as it got it: a string.
                    "workspace_id": str(workspace_id),
                    "resources": [f"/project_download/{r['path']}" for r in sorted(stored, key=lambda r: r["id"])],
                }
            )


# ---------------------------------------------------------------------------
# Where Django answers differently on purpose
# ---------------------------------------------------------------------------


def without_scan_timestamps(recorded, actual):
    """Drop the timestamps of resources the recording shows without any.

    The Flask app created the rows the scan job reported without timestamps;
    the Django app records when they were found. Only those are dropped: a
    resource the recording shows with timestamps must have them.
    """
    if isinstance(recorded, list) and isinstance(actual, list):
        return [without_scan_timestamps(r, a) for r, a in zip(recorded, actual)] + actual[len(recorded):]
    if not (isinstance(recorded, dict) and isinstance(actual, dict)):
        return actual
    actual = dict(actual)
    if "resource_type" in recorded and recorded.get("id", -1) > 0:
        for key in ("timestamp_created", "timestamp_updated"):
            if recorded.get(key) is None:
                actual.pop(key, None)
    for key, value in recorded.items():
        if key in actual and key != "origin":
            if key == "resources" and isinstance(value, list) and isinstance(actual[key], list):
                by_id = {r.get("id"): r for r in value}
                actual[key] = [without_scan_timestamps(by_id.get(a.get("id"), {}), a) for a in actual[key]]
            else:
                actual[key] = without_scan_timestamps(value, actual[key])
    return actual


def _created_resource(test, exchange, response, actual, submitted):
    # Flask echoed the origin after setting its name for the copy task, with a
    # stray comma that made it a one-element list (``"name": ["example.ipynb"]``);
    # the name never reached the database. The origin comes back as stored.
    expected = json.loads(json.dumps(exchange["response"]["body"]))
    for resource in [expected] + list(expected.get("resources") or []):
        origin = resource.get("origin") or {}
        if isinstance(origin.get("name"), list):
            del origin["name"]
    test.assertEqual(response.status_code, exchange["response"]["status"], actual)
    test.assertSameBody(
        mask_timestamps(expected, False),
        mask_timestamps(without_scan_timestamps(expected, actual), True),
        exchange["name"],
    )
    test.check_workflows(exchange.get("workflows") or [], submitted, exchange["name"])


def _cloned(test, exchange, response, actual, submitted):
    # Flask copied the source row without loading its relations: the clone
    # lost the tags but kept last_opened_resource_id, which named one of the
    # *source's* resources. The clone keeps the tags and opens nothing yet.
    source_id = int(re.search(r"/workspace/(\d+)", _by_name("workspace clone")["request"]["path"]).group(1))
    source = [e for e in EXCHANGES[: EXCHANGES.index(_by_name("workspace clone"))]
              if e["request"]["path"] == f"/workspace/{source_id}" and e["request"]["method"] == "GET"][-1]
    expected = dict(exchange["response"]["body"], tags=source["response"]["body"]["tags"])
    expected.pop("last_opened_resource_id", None)
    if "user" not in expected:
        # The clone's own response was the bare row, without its owner.
        actual = {k: v for k, v in actual.items() if k != "user"}
    test.assertEqual(response.status_code, exchange["response"]["status"], actual)
    test.assertSameBody(
        mask_timestamps(expected, False),
        mask_timestamps(without_scan_timestamps(expected, actual), True),
        exchange["name"],
    )
    test.check_workflows(exchange.get("workflows") or [], submitted, exchange["name"])


def _flask_failed(exchange, status=500):
    assert exchange["response"]["status"] == status, exchange["response"]


def _repository_update(test, exchange, response, actual, submitted):
    # Flask: 500 "A parameter was passed in that is not a property in the model
    # schema. The parameter is user." — the portal's edit dialog sends the
    # repository it read, `user` included, so editing a repository never worked.
    _flask_failed(exchange)
    sent = exchange["request"]["json"]
    test.assertEqual(response.status_code, 200, actual)
    test.assertEqual(actual["summary"], sent["summary"])
    test.assertEqual([t["tag"] for t in actual["tags"]], [t["tag"] for t in sent["tags"]])
    test.assertEqual(actual["user_id"], RECORDING["me"])


def _resource_update(test, exchange, response, actual, submitted):
    # Flask: 500 "The parameter is path" — a resource as read could not be saved back.
    _flask_failed(exchange)
    test.assertEqual(response.status_code, 200, actual)
    test.assertEqual(actual["name"], exchange["request"]["json"]["name"])
    test.assertEqual(actual["path"], exchange["request"]["json"]["path"])


def _gone(test, exchange, response, actual, submitted):
    # Flask dereferenced the missing object and crashed with a 500.
    _flask_failed(exchange)
    test.assertEqual(response.status_code, 404, actual)


def _workspace_update(test, exchange, response, actual, submitted):
    # Flask: the update replaced the workspace's resources with the ones in the
    # body, and the portal's editor sends none, so every edit emptied the
    # workspace (until the next scan). The resources stay.
    resources_before = _by_name("workspace read before edit")["response"]["body"]["resources"]
    test.assertEqual(exchange["response"]["body"]["resources"], [])
    test.assertEqual(response.status_code, 200, actual)
    expected = dict(exchange["response"]["body"], resources=resources_before)
    test.assertSameBody(
        mask_timestamps(expected, False),
        mask_timestamps(without_scan_timestamps(expected, actual), True),
        exchange["name"],
    )


def _detach_resources(test, exchange):
    # The recording continues from Flask's outcome: the workspace without resources.
    workspace_id = int(exchange["request"]["path"].split("/")[2])
    models.WorkspaceResource.objects.filter(workspace_id=workspace_id).update(workspace=None)


def _gallery_add(test, exchange, response, actual, submitted):
    # Flask: 500 "_save_image() got an unexpected keyword argument 'id'".
    _flask_failed(exchange)
    test.assertEqual(response.status_code, 200, actual)
    test.assertEqual(actual, "Saved")
    workspace_id = int(exchange["request"]["path"].split("/")[2])
    test.assertEqual(models.WorkspaceImage.objects.filter(workspace_id=workspace_id).count(), 1)


def _refresh(test, exchange, response, actual, submitted):
    # Flask: 500 — with nothing to copy the DAG started with an empty step
    # group, which Argo rejects ("steps[0] in body must be of type array").
    # Every refresh the portal sends when showing a workspace failed. Now it
    # submits the scan on its own: the import workflow without its copy step.
    _flask_failed(exchange)
    test.assertEqual(response.status_code, 200, actual)
    test.assertEqual(actual, "Scheduled")
    test.assertEqual(len(submitted), 1)

    imported = signature(_by_name("workspace import from repository")["workflows"][0]["spec"])
    scan = [name for name in imported["templates"] if name.startswith("workspaces-scan-workspace")]
    expected = dict(imported, templates={
        name: template for name, template in imported["templates"].items()
        if name == imported["entrypoint"] or name in scan
    })
    expected["templates"][imported["entrypoint"]] = dict(
        imported["templates"][imported["entrypoint"]], steps=[scan]
    )
    found = differences(expected, signature(submitted[0]["spec"]))
    test.assertFalse(found, "\n".join(found))


def _dandi_upload_refused(test, exchange, response, actual, submitted):
    # Flask had OSB sign with the DANDI key of whichever Keycloak user the body
    # named, for any OSB token. The body's username now names stored credentials
    # among those adapters.dandi.uploads.credentials lends to the token's client
    # (none here; the recording's caller used the portal's), and the rest are
    # refused before any key is read or path checked.
    test.assertEqual(response.status_code, 403, actual)
    test.assertIn("are available to tokens issued to", actual)
    test.assertEqual(submitted, [])


DIVERGENCES = {
    "dandi urls unknown user": {"check": _dandi_upload_refused},
    "dandi validate foreign path": {"check": _dandi_upload_refused},
    "repository update": {"check": _repository_update, "rollback": True},
    "resource update": {"check": _resource_update, "rollback": True},
    "resource read deleted": {"check": _gone},
    "workspace update": {"check": _workspace_update, "realign": _detach_resources},
    "workspace gallery add": {"check": _gallery_add, "rollback": True},
    "workspace refresh": {"check": _refresh},
    "workspace clone": {"check": _cloned},
    "resource add by url": {"check": _created_resource},
    "workspace create with resource": {"check": _created_resource},
    "workspace read clone": {"check": _cloned},
    "repository read deleted": {"check": _gone},
}
