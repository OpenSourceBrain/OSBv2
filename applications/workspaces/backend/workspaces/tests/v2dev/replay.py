"""Replaying the v2dev recordings against the Django application.

A recording (see ``record.py``) is a list of exchanges captured from the Flask
implementation: the request the portal sent and the response it got. Replaying
one means seeding the database with what the recording shows, sending the same
request through the ninja test client as the same caller, and comparing the
answer with the recorded one.

Comparisons are structural: ``null`` and an absent key are the same thing (the
Flask app omitted nulls in lists but not in single objects, and the generated
clients treat both alike), everything else must match exactly unless the test
states why it differs.
"""

import base64
import re
import datetime
import json
import os
from contextlib import contextmanager
from unittest import mock
from urllib.parse import parse_qsl

from cloudharness_django.models import Member
from django.contrib.auth.models import User

from workspaces import models
from workspaces.services.tag_service import set_tags
from workspaces.tests.utils import ApiTestCase

HERE = os.path.dirname(os.path.abspath(__file__))
RECORDINGS = os.path.join(HERE, "recordings")

#: Set to re-record the provider APIs (GitHub, BioModels, DANDI) the replays
#: need, against the live services.
RECORD_PROVIDERS = os.environ.get("OSB_RECORD_PROVIDERS")


def load(name):
    with open(os.path.join(RECORDINGS, f"{name}.json")) as handle:
        return json.load(handle)


def parse_timestamp(value):
    """A recorded timestamp as the database holds it: naive UTC."""
    if not value:
        return None
    parsed = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return parsed


# ---------------------------------------------------------------------------
# Normalization and comparison
# ---------------------------------------------------------------------------


def normalize(value):
    """Drop nulls recursively: the generated clients read ``null`` as absent."""
    if isinstance(value, dict):
        return {k: normalize(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [normalize(v) for v in value]
    return value


def canonical(value):
    """Order what has no meaningful order.

    Workspace resources: the Flask app listed them in the table's physical
    order, which moves a row to the end whenever it is updated, so only the set
    is comparable. Stored resources come in id order, the synthesized
    "importing" placeholders (id -1) last.
    """
    if isinstance(value, dict):
        value = {k: canonical(v) for k, v in value.items()}
        if isinstance(value.get("resources"), list):
            value["resources"] = sorted(
                value["resources"], key=lambda r: (r.get("id", 0) < 0, r.get("id", 0))
            )
        return value
    if isinstance(value, list):
        return [canonical(v) for v in value]
    return value


def differences(expected, actual, path="$"):
    """Every place where ``actual`` departs from ``expected``, as readable lines."""
    expected, actual = canonical(normalize(expected)), canonical(normalize(actual))
    found = []

    def walk(exp, act, where):
        if isinstance(exp, dict) and isinstance(act, dict):
            for key in sorted(set(exp) | set(act)):
                if key not in act:
                    found.append(f"{where}.{key}: missing (expected {_short(exp[key])})")
                elif key not in exp:
                    found.append(f"{where}.{key}: unexpected {_short(act[key])}")
                else:
                    walk(exp[key], act[key], f"{where}.{key}")
        elif isinstance(exp, list) and isinstance(act, list):
            if len(exp) != len(act):
                found.append(f"{where}: {len(act)} items, expected {len(exp)}")
            for index, (e, a) in enumerate(zip(exp, act)):
                walk(e, a, f"{where}[{index}]")
        elif exp != act:
            found.append(f"{where}: {_short(act)} != expected {_short(exp)}")

    walk(expected, actual, path)
    return found


def _short(value, limit=120):
    text = json.dumps(value)
    return text if len(text) <= limit else text[:limit] + "..."


# ---------------------------------------------------------------------------
# Seeding the database from recorded payloads
# ---------------------------------------------------------------------------


def seed_tag(tag):
    if not tag or tag.get("id") is None:
        return None
    row, _ = models.Tag.objects.update_or_create(id=tag["id"], defaults={"tag": tag.get("tag")})
    return row


def seed_resource(resource, workspace_id):
    if resource.get("id", -1) < 0:
        return None  # the "importing" placeholders are synthesized, not stored
    origin = resource.get("origin")
    row, _ = models.WorkspaceResource.objects.update_or_create(
        id=resource["id"],
        defaults=dict(
            name=resource["name"],
            status=resource.get("status") or "p",
            timestamp_created=parse_timestamp(resource.get("timestamp_created")),
            timestamp_updated=parse_timestamp(resource.get("timestamp_updated")),
            timestamp_last_opened=parse_timestamp(resource.get("timestamp_last_opened")),
            resource_type=resource.get("resource_type") or "u",
            origin=json.dumps(normalize(origin)) if origin is not None else None,
            folder=resource.get("path"),
            workspace_id=workspace_id,
        ),
    )
    return row


def seed_workspace(workspace):
    storage = workspace.get("storage")
    if storage and storage.get("id") is not None:
        models.VolumeStorage.objects.update_or_create(id=storage["id"], defaults={"name": storage["name"]})
    row, _ = models.Workspace.objects.update_or_create(
        id=workspace["id"],
        defaults=dict(
            name=workspace["name"],
            description=workspace.get("description") or "",
            timestamp_created=parse_timestamp(workspace.get("timestamp_created")),
            timestamp_updated=parse_timestamp(workspace.get("timestamp_updated")),
            last_opened_resource_id=workspace.get("last_opened_resource_id"),
            thumbnail=workspace.get("thumbnail"),
            user_id=workspace.get("user_id"),
            publicable=bool(workspace.get("publicable")),
            featured=bool(workspace.get("featured")),
            license=workspace.get("license"),
            storage_id=(storage or {}).get("id"),
        ),
    )
    set_tags(row, [t for t in (seed_tag(tag) for tag in workspace.get("tags") or []) if t])
    for image in workspace.get("gallery") or []:
        models.WorkspaceImage.objects.update_or_create(
            id=image["id"], defaults={"image": image["image"], "workspace": row}
        )
    for collaborator in workspace.get("collaborators") or []:
        models.WorkspaceCollaborator.objects.update_or_create(
            id=collaborator["id"], defaults={"user_id": collaborator["user_id"], "workspace": row}
        )
    for resource in workspace.get("resources") or []:
        seed_resource(resource, row.id)
    return row


def seed_repository(repository):
    row, _ = models.OSBRepository.objects.update_or_create(
        id=repository["id"],
        defaults=dict(
            name=repository["name"],
            summary=repository.get("summary"),
            repository_type=repository["repository_type"],
            content_types=repository.get("content_types") or "",
            auto_sync=repository.get("auto_sync", True),
            uri=repository["uri"],
            default_context=repository.get("default_context"),
            thumbnail=repository.get("thumbnail"),
            user_id=repository.get("user_id"),
            timestamp_created=parse_timestamp(repository.get("timestamp_created")),
            timestamp_updated=parse_timestamp(repository.get("timestamp_updated")),
        ),
    )
    set_tags(row, [t for t in (seed_tag(tag) for tag in repository.get("tags") or []) if t])
    return row


def seed_from_exchanges(exchanges):
    """Seed every object a set of exchanges shows.

    Tags first, then workspaces and repositories; the last payload seen for an
    object wins, so seed from a single snapshot in time.
    """
    for exchange in exchanges:
        if exchange.get("response", {}).get("status") != 200:
            continue
        body = exchange["response"]["body"]
        path = exchange["request"]["path"]
        if not isinstance(body, dict):
            continue
        if path == "/tag":
            for tag in body.get("tags") or []:
                seed_tag(tag)
        elif path == "/workspace":
            for workspace in body.get("workspaces") or []:
                seed_workspace(workspace)
        elif path.startswith("/workspace/") and path.count("/") == 2 and "id" in body:
            seed_workspace(body)
        elif path == "/osbrepository":
            for repository in body.get("osbrepositories") or []:
                seed_repository(repository)


def users_of(recording):
    """Every user object a recording shows, keyed by id."""
    users = {}

    def walk(node):
        if isinstance(node, dict):
            user = node.get("user")
            if isinstance(user, dict) and user.get("id"):
                users[user["id"]] = user
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(recording)
    return users


# ---------------------------------------------------------------------------
# Test case
# ---------------------------------------------------------------------------


class ReplayTestCase(ApiTestCase):
    """Replays exchanges of a recording as the user who made them."""

    recording_name = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.recording = load(cls.recording_name)
        cls.recorded_users = users_of(cls.recording)

    def setUp(self):
        super().setUp()
        recording = self.recording
        self.administrators = tuple(
            user_id for user_id, info in recording["users"].items() if info.get("administrator")
        )
        self.me = self.make_member(recording["me"])

        # Keycloak answers with the user objects the recording shows; an id it
        # never showed is unknown, as a deleted account is.
        auth_client = self.auth_client

        def get_user(user_id, *args, **kwargs):
            user = self.recorded_users.get(user_id)
            if user is None:
                raise Exception(f"user {user_id} not found")
            return {
                "id": user["id"],
                "firstName": user.get("first_name", ""),
                "lastName": user.get("last_name", ""),
                "username": user.get("username", ""),
                "email": user.get("email", ""),
            }

        auth_client.get_user.side_effect = get_user

    def make_member(self, kc_id):
        user, _ = User.objects.get_or_create(username=kc_id)
        Member.objects.get_or_create(user=user, kc_id=kc_id)
        return user

    # -- replay ---------------------------------------------------------

    def replay(self, exchange, path=None, query=None, body=None):
        """Send an exchange's request; ``path``/``query``/``body`` override the recorded ones."""
        request = exchange["request"]
        path = path if path is not None else request["path"]
        query = query if query is not None else request["query"]
        user = self.me if exchange.get("user") else None
        url = path + (f"?{query}" if query else "")

        kwargs = {}
        if user is not None:
            kwargs["headers"] = {"Authorization": "Bearer test-token"}
            kwargs["user"] = user
        method = request["method"].lower()
        if request.get("files"):
            from django.core.files.uploadedfile import SimpleUploadedFile

            kwargs["FILES"] = {
                field: SimpleUploadedFile(
                    spec["filename"], base64.b64decode(spec["content_base64"]), spec["content_type"]
                )
                for field, spec in request["files"].items()
            }
        elif method in ("post", "put", "patch") or (body is not None):
            payload = body if body is not None else request.get("json")
            if payload is not None:
                kwargs["json"] = payload
        return getattr(self.client_api, method)(url, **kwargs)

    @staticmethod
    def body(response):
        if response.status_code == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            return response.content.decode()

    def assertSameBody(self, expected, actual, context=""):
        found = differences(expected, actual)
        if found:
            self.fail(f"{context}\n" + "\n".join(found[:40]) + (f"\n... {len(found) - 40} more" if len(found) > 40 else ""))


def query_params(query):
    return dict(parse_qsl(query or "", keep_blank_values=True))


# ---------------------------------------------------------------------------
# Provider APIs (GitHub, BioModels, DANDI)
# ---------------------------------------------------------------------------


_RECORDED_PROVIDER_CALLS = {}


@contextmanager
def provider_http(name):
    """Serve the provider HTTP calls recorded in ``recordings/<name>.yaml``.

    With ``OSB_RECORD_PROVIDERS`` set the calls go to the live services instead
    and the file is re-recorded, with every call made under that name during
    the test run.
    """
    # Imported here, not skipped without it: these replays must not pass
    # silently where the test requirements are missing.
    import responses
    from responses import _recorder

    path = os.path.join(RECORDINGS, f"{name}.yaml")
    if RECORD_PROVIDERS:
        recorder = _recorder.Recorder()
        with recorder:
            try:
                yield recorder
            finally:
                calls = _RECORDED_PROVIDER_CALLS.setdefault(name, [])
                calls.extend(recorder.get_registry().registered)
                recorder.dump_to_file(file_path=path, registered=calls)
                strip_headers(path)
        return

    # First match: a URL asked for twice gets its recorded answers in turn.
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mocked:
        if os.path.exists(path):
            mocked._add_from_file(file_path=path)
        yield mocked


def strip_headers(path):
    """Keep only what the adapters read of a recorded answer: status, type, body.

    Headers carry cookies and request ids that have no place in the tree.
    """
    import yaml

    with open(path) as handle:
        recorded = yaml.safe_load(handle)
    for entry in recorded.get("responses") or []:
        entry["response"].pop("headers", None)
    with open(path, "w") as handle:
        yaml.safe_dump(recorded, handle, sort_keys=False, width=1000000)


def no_github_credentials():
    """The adapters read GitHub credentials from a secret; recordings are made without."""
    return mock.patch(
        "workspaces.services.osbrepository_adapters.githubadapter.get_secret",
        side_effect=Exception("no secret in tests"),
    )


# ---------------------------------------------------------------------------
# Replaying writes: ids and timestamps
# ---------------------------------------------------------------------------

TIMESTAMP_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?$")


def mask_timestamps(value, require_utc_marker):
    """Replace timestamps by a marker, keeping only whether they are well formed.

    Objects written while replaying get the replay's clock, so only the format
    is comparable: an ISO timestamp that ends with ``Z``. The Flask app forgot
    the ``Z`` in a few places (a clone's response), so recorded values are held
    to the format only, replayed ones to the ``Z`` as well.
    """
    if isinstance(value, dict):
        return {
            k: _mask(v, require_utc_marker) if k.startswith("timestamp_") else mask_timestamps(v, require_utc_marker)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [mask_timestamps(v, require_utc_marker) for v in value]
    return value


def _mask(value, require_utc_marker):
    if not isinstance(value, str):
        return value
    if value.endswith("Z") and TIMESTAMP_RE.match(value[:-1]):
        return "<timestamp>"
    if not require_utc_marker and TIMESTAMP_RE.match(value):
        return "<timestamp>"
    return f"<malformed timestamp {value}>"


def recorded_objects(path, body):
    """(model, id) of every stored object a recorded body shows."""
    found = []

    def workspace(w):
        found.append((models.Workspace, w.get("id")))
        found.extend((models.Tag, t.get("id")) for t in w.get("tags") or [])
        found.extend((models.WorkspaceResource, r.get("id")) for r in w.get("resources") or [] if r.get("id", -1) > 0)
        found.extend((models.WorkspaceImage, g.get("id")) for g in w.get("gallery") or [])

    def repository(r):
        found.append((models.OSBRepository, r.get("id")))
        found.extend((models.Tag, t.get("id")) for t in r.get("tags") or [])

    if not isinstance(body, dict):
        return []
    if path.startswith("/workspaceresource"):
        found.append((models.WorkspaceResource, body.get("id")))
    elif path == "/workspace" and "workspaces" in body:
        for w in body["workspaces"]:
            workspace(w)
    elif path.startswith("/workspace") and "name" in body and "description" in body:
        workspace(body)
    elif path == "/osbrepository" and "osbrepositories" in body:
        for r in body["osbrepositories"]:
            repository(r)
    elif path.startswith("/osbrepository") and "repository_type" in body:
        repository(body)
    return [(model, pk) for model, pk in found if isinstance(pk, int) and pk > 0]


def align_next_id(model, next_id):
    """Make the next row inserted into ``model``'s table get ``next_id``.

    Replays then create objects with the ids the recording shows, so paths,
    volume names and payloads compare without translating ids.
    """
    from django.db import connection

    table = model._meta.db_table
    with connection.cursor() as cursor:
        if connection.vendor == "sqlite":
            cursor.execute("UPDATE sqlite_sequence SET seq = %s WHERE name = %s", [next_id - 1, table])
            if cursor.rowcount == 0:
                cursor.execute("INSERT INTO sqlite_sequence (name, seq) VALUES (%s, %s)", [table, next_id - 1])
        elif connection.vendor == "postgresql":
            cursor.execute(
                "SELECT setval(pg_get_serial_sequence(%s, 'id'), %s, false)",
                [connection.ops.quote_name(table), next_id],
            )
        else:  # pragma: no cover
            raise NotImplementedError(connection.vendor)


def align_ids_for(path, body):
    """Before a replayed request creates objects, line the sequences up with the recording."""
    new = {}
    for model, pk in recorded_objects(path, body):
        if not model.objects.filter(id=pk).exists():
            new.setdefault(model, []).append(pk)
    for model, ids in new.items():
        align_next_id(model, min(ids))
