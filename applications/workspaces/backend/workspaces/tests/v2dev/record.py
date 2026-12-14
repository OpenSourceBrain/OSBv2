"""Record real API exchanges against a deployed workspaces application.

The recordings under ``recordings/`` are the reference the replay tests
(``test_v2dev_*.py``) hold the Django implementation to: they were captured from
the Flask implementation deployed on https://www.v2dev.opensourcebrain.org, with
the requests the OSB portal itself sends (see ``PORTAL_QUERIES``, scraped from
the portal's own traffic) plus the write flows it drives.

Re-recording CREATES AND DELETES workspaces and a repository on the target
deployment (only the ones it creates itself, all named ``osb-api-recording*``),
and submits a handful of small import workflows. It needs a user that is a
realm administrator, as some recorded calls are administrator-only::

    cd applications/workspaces/backend
    OSB_USERNAME=... OSB_PASSWORD=... python -m workspaces.tests.v2dev.record

Options: ``--base`` (portal URL), ``--only`` (comma separated scenarios).

User identities are pseudonymized before anything is written: Keycloak ids are
replaced with stable fake UUIDs, names and emails with placeholders, and
secrets that cloudharness copies into workflow pods are dropped.
"""

import argparse
import base64
import datetime
import json
import os
import re
import sys
import time
import uuid
from urllib.parse import urlencode, urlsplit

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
RECORDINGS = os.path.join(HERE, "recordings")

# A 1x1 PNG: thumbnails and gallery images are uploaded as multipart files.
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)

# Tiny public sources, so the recorded imports cost the deployment next to nothing.
GITHUB_REPOSITORY = "https://github.com/OpenSourceBrain/BindsNETShowcase"
GITHUB_BRANCH = "main"
URL_RESOURCE = (
    "https://raw.githubusercontent.com/OpenSourceBrain/NeuroElectroSciUnit/master/example.ipynb"
)

# What the portal sent while browsing (scraped with a headless browser from
# its network traffic, anonymously and logged in). `{me}` is the caller's id.
PORTAL_QUERIES = [
    ("GET", "/tag", ""),
    ("GET", "/workspace", "page=1&per_page=24&q=publicable%3Dtrue%2Bfeatured%3Dtrue&tags="),
    ("GET", "/workspace", "page=1&per_page=24&q=publicable%3Dtrue&tags="),
    ("GET", "/workspace", "page=1&per_page=24&q=publicable%3Dtrue%2Bname__like%3Dtest%2Bdescription__like%3Dtest&tags="),
    ("GET", "/workspace", "page=1&per_page=24&q=publicable%3Dtrue%2Bname__like%3Dworkspace%2Bdescription__like%3Dworkspace&tags="),
    ("GET", "/osbrepository", "page=1&per_page=24&q=&tags=&types="),
    ("GET", "/osbrepository", "page=1&per_page=24&q=name__like%3D%25neuroml%25%2Bsummary__like%3D%25neuroml%25&tags=&types="),
    ("GET", "/osbrepository", "page=2&per_page=24&q=name__like%3D%25neuroml%25%2Bsummary__like%3D%25neuroml%25&tags=&types="),
]
PORTAL_QUERIES_AUTHENTICATED = [
    ("GET", "/workspace", "page=1&per_page=24&q=&tags="),
    ("GET", "/workspace", "page=1&per_page=24&q=name__like%3Dtest%2Bdescription__like%3Dtest&tags="),
    ("GET", "/workspace", "page=1&per_page=1000&q=user_id%3D{me}&tags="),
    ("GET", "/workspace", "page=1&per_page=1000&q=publicable%3Dtrue%2Buser_id%3D{me}&tags="),
    ("GET", "/osbrepository", "page=1&per_page=1000&user_id={me}"),
]
# Variations the portal can produce (tag/type filters, paging) and edge cases
# a client can hit.
EXTRA_QUERIES = [
    ("GET", "/osbrepository", "page=1&per_page=24&q=&tags=&types=experimental"),
    ("GET", "/osbrepository", "page=1&per_page=24&q=&tags=&types=modeling%2Bexperimental"),
    ("GET", "/osbrepository", "page=1&per_page=5&q=uri__like%3DBindsNETShowcase%2Buri__like%3DNeuroElectroSciUnit"),
    ("GET", "/osbrepository", "page=1&per_page=5&q=repository_type%3Ddandi"),
    ("GET", "/osbrepository", "page=1&per_page=5&q=repository_type%3Dfigshare"),
    ("GET", "/osbrepository", "page=1&per_page=5&q=repository_type%3Dbiomodels"),
    ("GET", "/osbrepository", "page=99999&per_page=24"),
    ("GET", "/workspace", "page=99999&per_page=24&q=publicable%3Dtrue"),
    ("GET", "/workspace", "page=1&per_page=24&q=publicable%3Dfalse"),
    ("GET", "/workspace", "page=1&per_page=24&q=featured%3Dtrue"),
    ("GET", "/tag", "page=2&per_page=5"),
    ("GET", "/tag", "page=1&per_page=5&q=tag__like%3Dneuro"),
    ("GET", "/tag/1", ""),
    ("GET", "/tag/999999999", ""),
    ("GET", "/live", ""),
    ("GET", "/ready", ""),
]
EXTRA_QUERIES_AUTHENTICATED = [
    ("GET", "/volumestorage", ""),
    ("GET", "/user-resource-counts", ""),
    ("GET", "/workspace/999999999", ""),
    ("GET", "/workspace/999999999/open", ""),
    ("GET", "/workspaceresource/999999999", ""),
    ("GET", "/osbrepository/999999999", ""),
]
ANONYMOUS_WRITES = [
    ("POST", "/workspace", {"name": "x", "description": "x"}),
    ("POST", "/osbrepository", {"name": "x", "repository_type": "github", "content_types": "modeling", "uri": "x"}),
    ("POST", "/workspaceresource", {"name": "x", "resource_type": "u"}),
    ("GET", "/volumestorage", None),
    ("GET", "/user-resource-counts", None),
]


def without_nulls(value):
    """What the portal sends back of an object it read.

    The generated client turns ``null`` into ``undefined`` when it parses a
    response and drops ``undefined`` keys when it serializes a request.
    """
    if isinstance(value, dict):
        return {k: without_nulls(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [without_nulls(v) for v in value]
    return value


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


class Recorder:
    def __init__(self, base, username, password):
        self.base = base.rstrip("/")
        self.api = self.base + "/proxy/workspaces/api"
        self.username = username
        self.password = password
        config = requests.get(self.base + "/keycloak.json", timeout=30).json()
        self.token_url = (
            f"{config['auth-server-url']}/realms/{config['realm']}/protocol/openid-connect/token"
        )
        self.client_id = config["resource"]
        self.argo = self.base.replace("://www.", "://argo.")
        self.namespace = None
        self._token = None
        self._token_expiry = 0
        self.me = self._claims()["sub"]
        self.exchanges = []
        # Everything a recording mentions about a user, for the pseudonymizer.
        self.users = {}

    # -- auth ------------------------------------------------------------

    def token(self):
        if time.time() > self._token_expiry - 30:
            response = requests.post(
                self.token_url,
                data={
                    "grant_type": "password",
                    "client_id": self.client_id,
                    "username": self.username,
                    "password": self.password,
                },
                timeout=30,
            )
            response.raise_for_status()
            body = response.json()
            self._token = body["access_token"]
            self._token_expiry = time.time() + body["expires_in"]
        return self._token

    def _claims(self):
        payload = self.token().split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload))

    # -- API calls -------------------------------------------------------

    def call(self, name, method, path, query="", body=None, files=None, auth=True, note=None,
             watch_workspaces=(), watch_created=False, expect=None):
        """Perform one request and record it.

        ``watch_workspaces`` lists the workspace ids whose new Argo workflows
        should be attributed to this call; ``watch_created`` adds the id of the
        workspace the call creates.
        """
        query = query.format(me=self.me) if query else ""
        url = self.api + path + (("?" + query) if query else "")
        headers = {"Authorization": f"Bearer {self.token()}"} if auth else {}
        watching = watch_workspaces or watch_created
        before = self.workflow_names() if watching else None

        kwargs = {}
        recorded_files = None
        if files:
            kwargs["files"] = {
                field: (filename, content, content_type)
                for field, (filename, content, content_type) in files.items()
            }
            recorded_files = {
                field: {
                    "filename": filename,
                    "content_type": content_type,
                    "content_base64": base64.b64encode(content).decode(),
                }
                for field, (filename, content, content_type) in files.items()
            }
        elif body is not None:
            kwargs["json"] = body

        response = requests.request(method, url, headers=headers, timeout=120, **kwargs)
        try:
            response_body = response.json()
        except ValueError:
            response_body = response.text
        print(f"  {method} {path}{'?' + query if query else ''} -> {response.status_code}")
        if expect is not None and response.status_code != expect:
            print(f"    UNEXPECTED (wanted {expect}): {str(response_body)[:300]}")

        exchange = {
            "name": name,
            "user": "me" if auth else None,
            "request": {
                "method": method,
                "path": path,
                "query": query,
                "json": body if not files else None,
                "files": recorded_files,
            },
            "response": {
                "status": response.status_code,
                "content_type": response.headers.get("content-type", "").split(";")[0],
                "body": response_body,
            },
        }
        if note:
            exchange["note"] = note
        if watching:
            watched = list(watch_workspaces)
            if watch_created and isinstance(response_body, dict) and response_body.get("id"):
                watched.append(response_body["id"])
            exchange["workflows"] = self.new_workflows(before, watched)
        self.exchanges.append(exchange)
        return response.status_code, response_body

    # -- Argo ------------------------------------------------------------

    def argo_get(self, path, **params):
        response = requests.get(
            f"{self.argo}/api/v1{path}",
            headers={"Authorization": f"Bearer {self.token()}"},
            params=params,
            timeout=60,
        )
        response.raise_for_status()
        return response.json()

    def argo_namespace(self):
        if self.namespace is None:
            self.namespace = self.argo_get("/info")["managedNamespace"]
        return self.namespace

    def workflow_names(self):
        listing = self.argo_get(
            f"/workflows/{self.argo_namespace()}",
            **{"listOptions.limit": 500, "fields": "items.metadata.name"},
        )
        return {w["metadata"]["name"] for w in listing.get("items") or []}

    def workflow(self, name):
        return self.argo_get(f"/workflows/{self.argo_namespace()}/{name}")

    def new_workflows(self, before, workspace_ids, wait=8):
        """Workflows submitted since ``before`` that run against the given workspaces."""
        workspace_ids = {str(w) for w in workspace_ids}
        time.sleep(wait)
        found = []
        for name in sorted(self.workflow_names() - before):
            workflow = self.workflow(name)
            labels = {
                (t.get("metadata") or {}).get("labels", {}).get("workspace", "").strip()
                for t in workflow["spec"]["templates"]
            }
            if labels & workspace_ids:
                print(f"    workflow {name} ({workflow.get('status', {}).get('phase')})")
                found.append({"name": name, "spec": workflow["spec"]})
        return found

    def wait_for_workflows(self, names, timeout=600):
        """Wait until the named workflows completed; return their final phase."""
        deadline = time.time() + timeout
        phases = {}
        while time.time() < deadline:
            for name in names:
                if phases.get(name) in ("Succeeded", "Failed", "Error"):
                    continue
                try:
                    phases[name] = self.workflow(name).get("status", {}).get("phase")
                except requests.HTTPError:
                    phases[name] = "Gone"
            if all(p in ("Succeeded", "Failed", "Error", "Gone") for p in phases.values()):
                break
            time.sleep(10)
        print(f"    workflows done: {phases}")
        return phases

    def wait_for_resources(self, workspace_id, predicate, timeout=300):
        """Poll the workspace until its resources satisfy ``predicate``."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            response = requests.get(
                f"{self.api}/workspace/{workspace_id}",
                headers={"Authorization": f"Bearer {self.token()}"},
                timeout=60,
            )
            if response.ok and predicate(response.json().get("resources", [])):
                return True
            time.sleep(10)
        print(f"    resources of workspace {workspace_id} never settled")
        return False

    # -- scenarios -------------------------------------------------------

    def scenario_browse(self):
        """The portal's read-only traffic, anonymous and logged in."""
        for method, path, query in PORTAL_QUERIES + EXTRA_QUERIES:
            self.call(f"anonymous {path}?{query}", method, path, query, auth=False)
        for method, path, query in PORTAL_QUERIES + PORTAL_QUERIES_AUTHENTICATED + EXTRA_QUERIES_AUTHENTICATED:
            self.call(f"authenticated {path}?{query}", method, path, query)
        for method, path, body in ANONYMOUS_WRITES:
            self.call(f"anonymous {method} {path}", method, path, body=body, auth=False)

        # Every listed public workspace, and one repository of each provider.
        status, body = self.call("anonymous public workspaces", "GET", "/workspace",
                                 "page=1&per_page=100&q=publicable%3Dtrue", auth=False)
        for workspace in (body.get("workspaces", []) if status == 200 else [])[:3]:
            self.call(f"anonymous workspace {workspace['id']}", "GET", f"/workspace/{workspace['id']}", auth=False)
            self.call(f"authenticated workspace {workspace['id']}", "GET", f"/workspace/{workspace['id']}")
            # The portal refreshes the resources of every workspace it shows.
            self.call(f"anonymous refresh {workspace['id']}", "POST", f"/workspace/{workspace['id']}/import",
                      body={}, auth=False)

    def scenario_repositories(self):
        """Repository details of each provider type, and the info/description lookups.

        GitHub is covered by the lifecycle, on a repository small enough to keep
        in the recording.
        """
        for repository_type in ("dandi", "figshare", "biomodels"):
            status, body = self.call(
                f"list {repository_type}", "GET", "/osbrepository",
                f"page=1&per_page=1&q=repository_type%3D{repository_type}", auth=False)
            for repository in body.get("osbrepositories", []) if status == 200 else []:
                self.call(f"repository {repository_type}", "GET", f"/osbrepository/{repository['id']}", auth=False)
                if repository.get("default_context"):
                    self.call(f"repository {repository_type} context", "GET",
                              f"/osbrepository/{repository['id']}",
                              urlencode({"context": repository["default_context"]}), auth=False)
                self.call(f"info {repository_type}", "GET", "/osbrepository/info",
                          urlencode({"uri": repository["uri"], "repository_type": repository_type}), auth=False)
                self.call(f"description {repository_type}", "GET", "/osbrepository/description",
                          urlencode({"uri": repository["uri"], "repository_type": repository_type,
                                     "context": repository.get("default_context") or ""}), auth=False)
        self.call("info without uri", "GET", "/osbrepository/info", "repository_type=github", auth=False)
        self.call("info unknown type", "GET", "/osbrepository/info",
                  urlencode({"uri": GITHUB_REPOSITORY, "repository_type": "svn"}), auth=False)

    def scenario_lifecycle(self):
        """Create a repository and workspaces, import, add, clone, delete — as the portal does."""
        created_workspaces = []
        repository_id = None
        try:
            # --- repository, as the portal's "add repository" dialog does ---
            self.call("repository info", "GET", "/osbrepository/info",
                      urlencode({"uri": GITHUB_REPOSITORY, "repository_type": "github"}))
            self.call("repository description", "GET", "/osbrepository/description",
                      urlencode({"uri": GITHUB_REPOSITORY, "repository_type": "github", "context": GITHUB_BRANCH}))
            status, repository = self.call("repository create", "POST", "/osbrepository", body={
                "name": "osb-api-recording BindsNETShowcase",
                "summary": "Recorded by the workspaces API parity recorder",
                "repository_type": "github",
                "content_types": "modeling",
                "auto_sync": True,
                "uri": GITHUB_REPOSITORY,
                "default_context": GITHUB_BRANCH,
                "tags": [{"tag": "osb-api-recording"}, {"tag": "neuroml"}],
                "content_types_list": ["modeling"],
            }, expect=201)
            repository_id = repository["id"]
            status, repository = self.call("repository read", "GET", f"/osbrepository/{repository_id}")
            self.call("repository read with context", "GET", f"/osbrepository/{repository_id}",
                      urlencode({"context": GITHUB_BRANCH}))
            # The portal's edit dialog sends the object it read back, minus
            # timestamps, contexts, the resource tree and auto_sync.
            edited = without_nulls({k: v for k, v in repository.items() if k not in (
                "timestamp_created", "timestamp_modified", "timestamp_updated",
                "contexts", "context_resources", "auto_sync")})
            edited["summary"] = "Edited by the workspaces API parity recorder"
            edited["tags"] = edited.get("tags", []) + [{"tag": "osb-api-recording-edited"}]
            self.call("repository update", "PUT", f"/osbrepository/{repository_id}", body=edited)
            self.call("repository thumbnail", "POST", f"/osbrepository/{repository_id}/thumbnail/",
                      files={"thumbNail": ("blob", PNG_1X1, "image/png")})
            self.call("repository list mine", "GET", "/osbrepository", "page=1&per_page=1000&user_id={me}")

            # --- workspace created from the repository page ---
            status, workspace = self.call("workspace create", "POST", "/workspace", body={
                "name": "osb-api-recording from repository",
                "description": "osb-api-recording from repository",
                "publicable": False,
                "tags": [{"tag": "osb-api-recording"}],
                "resources": [],
            }, expect=201)
            workspace_id = workspace["id"]
            created_workspaces.append(workspace_id)
            self.call("workspace read", "GET", f"/workspace/{workspace_id}")

            # Import the repository's tree as the portal does: the selected
            # nodes' `resource`, or the root node when nothing is selected.
            tree = repository["context_resources"]
            notebook = None

            def find(node):
                nonlocal notebook
                if (node.get("resource") or {}).get("name", "").endswith(".ipynb"):
                    notebook = node
                for child in node.get("children") or []:
                    find(child)
            find(tree)
            folder = next(c for c in tree["children"] if c["resource"]["name"] == "NeuroML2")
            self.call("workspace import from repository", "POST", f"/workspace/{workspace_id}/import",
                      body={"resourceorigins": [notebook["resource"], folder["resource"]]},
                      watch_workspaces=[workspace_id])
            import_workflows = self.exchanges[-1]["workflows"]
            self.call("workspace read while importing", "GET", f"/workspace/{workspace_id}")
            self.wait_for_workflows([w["name"] for w in import_workflows])
            self.wait_for_resources(workspace_id, lambda rs: any(r.get("status") == "a" for r in rs))
            status, workspace = self.call("workspace read after import", "GET", f"/workspace/{workspace_id}")

            # --- add a resource by URL ---
            status, resource = self.call("resource add by url", "POST", "/workspaceresource", body={
                "name": "example.ipynb",
                "origin": {"path": URL_RESOURCE},
                "resource_type": "u",
                "workspace_id": workspace_id,
            }, watch_workspaces=[workspace_id], expect=201)
            add_workflows = self.exchanges[-1]["workflows"]
            resource_id = resource["id"]
            self.call("resource read pending", "GET", f"/workspaceresource/{resource_id}")
            self.call("resource open pending", "GET", f"/workspaceresource/{resource_id}/open")
            self.call("workspace read with pending resource", "GET", f"/workspace/{workspace_id}")
            self.wait_for_workflows([w["name"] for w in add_workflows])
            self.wait_for_resources(workspace_id, lambda rs: rs and all(r.get("status") == "a" for r in rs))
            status, workspace = self.call("workspace read after url import", "GET", f"/workspace/{workspace_id}")
            available = [r for r in workspace.get("resources", []) if r.get("status") == "a"]
            if available:
                self.call("resource open", "GET", f"/workspaceresource/{available[0]['id']}/open")
                self.call("resource read available", "GET", f"/workspaceresource/{available[0]['id']}")
                self.call("resource update", "PUT", f"/workspaceresource/{available[0]['id']}", body=without_nulls({
                    **{k: v for k, v in available[0].items() if k not in ("id", "timestamp_created", "timestamp_updated")},
                    "name": "renamed-by-recorder",
                }))

            # --- delete a resource (the one added by URL) ---
            self.call("resource delete", "DELETE", f"/workspaceresource/{resource_id}",
                      watch_workspaces=[workspace_id])
            self.call("resource read deleted", "GET", f"/workspaceresource/{resource_id}")
            self.wait_for_workflows([w["name"] for w in self.exchanges[-2]["workflows"]])
            self.call("workspace read after resource delete", "GET", f"/workspace/{workspace_id}")

            # --- edit, as the workspace editor does (no resources, no id) ---
            status, workspace = self.call("workspace read before edit", "GET", f"/workspace/{workspace_id}")
            edited = without_nulls({k: v for k, v in workspace.items() if k not in (
                "id", "resources", "timestamp_created", "timestamp_updated", "user")})
            edited["name"] = "osb-api-recording edited"
            edited["tags"] = edited.get("tags", []) + [{"tag": "osb-api-recording-edited"}]
            self.call("workspace update", "PUT", f"/workspace/{workspace_id}", body=edited)
            self.call("workspace read after edit", "GET", f"/workspace/{workspace_id}")
            self.call("workspace thumbnail", "POST", f"/workspace/{workspace_id}/thumbnail",
                      files={"thumbNail": ("blob", PNG_1X1, "image/png")})
            self.call("workspace gallery add", "POST", f"/workspace/{workspace_id}/gallery",
                      files={"image": ("gallery.png", PNG_1X1, "image/png")})
            status, workspace = self.call("workspace read with gallery", "GET", f"/workspace/{workspace_id}")
            for image in workspace.get("gallery", []):
                self.call("workspace gallery delete", "DELETE", f"/workspace/{workspace_id}/gallery/{image['id']}")
            self.call("workspace gallery delete missing", "DELETE", f"/workspace/{workspace_id}/gallery/999999999")
            self.call("workspace open", "GET", f"/workspace/{workspace_id}/open")
            self.call("workspace list mine", "GET", "/workspace", "page=1&per_page=1000&q=user_id%3D{me}&tags=")
            self.call("workspace list by tag", "GET", "/workspace", "page=1&per_page=24&q=&tags=osb-api-recording")
            self.call("workspace list by name", "GET", "/workspace",
                      "page=1&per_page=24&q=name__like%3Dosb-api-recording%2Bdescription__like%3Dosb-api-recording&tags=")

            # --- refresh, as the portal does on every workspace page ---
            self.call("workspace refresh", "POST", f"/workspace/{workspace_id}/import", body={},
                      watch_workspaces=[workspace_id])

            # --- clone ---
            status, clone = self.call("workspace clone", "PUT", f"/workspace/{workspace_id}/clone",
                                      watch_workspaces=[workspace_id], watch_created=True)
            if status == 200:
                created_workspaces.append(clone["id"])
                self.call("workspace read clone", "GET", f"/workspace/{clone['id']}")

            # --- a workspace created with a resource in its body ---
            status, workspace = self.call("workspace create with resource", "POST", "/workspace", body={
                "name": "osb-api-recording with resource",
                "description": "osb-api-recording with resource",
                "publicable": True,
                "tags": [],
                "resources": [{
                    "name": "example.ipynb",
                    "origin": {"path": URL_RESOURCE},
                    "resource_type": "u",
                    "status": "p",
                }],
            }, watch_created=True, expect=201)
            if status == 201:
                created_workspaces.append(workspace["id"])
                self.call("workspace read created with resource", "GET", f"/workspace/{workspace['id']}")

            # --- invalid bodies ---
            self.call("workspace create invalid", "POST", "/workspace", body={"description": "no name"})
            self.call("resource create invalid", "POST", "/workspaceresource", body={"name": "no type"})
            self.call("repository create invalid", "POST", "/osbrepository", body={"name": "no uri"})

            # --- notebook runs: request validation only, nothing is submitted ---
            self.call("run invalid path", "POST", f"/workspace/{workspace_id}/run", body={
                "repo": {"dir": "../escape"},
                "notebooks": ["a.ipynb"],
                "output_dir": "out",
                "results": {"notebooks": "executed", "log": "run.log"},
            })
            self.call("run missing fields", "POST", f"/workspace/{workspace_id}/run", body={"notebooks": []})
            self.call("run bad image", "POST", f"/workspace/{workspace_id}/run", body={
                "repo": {"dir": "run/repo"},
                "notebooks": ["a.ipynb"],
                "output_dir": "out",
                "results": {"notebooks": "run/executed", "log": "run/run.log"},
                "image": "docker.io/library/python:3",
            })
            self.call("run missing workspace", "POST", "/workspace/999999999/run", body={
                "repo": {"dir": "run/repo"},
                "notebooks": ["a.ipynb"],
                "output_dir": "out",
                "results": {"notebooks": "run/executed", "log": "run/run.log"},
            })
            # --- DANDI uploads: validation and configuration errors only ---
            self.call("dandi urls invalid", "POST", "/dandi/get_upload_urls", body={"instance": "nope"})
            self.call("dandi urls unknown user", "POST", "/dandi/get_upload_urls", body={
                "instance": "dandi-sandbox", "username": "osb-api-recording-nobody", "dandiset_id": "000001",
                "filename": "a.nwb", "size": 1, "dandi_etag": "0" * 32 + "-1",
            })
            self.call("dandi validate foreign path", "POST", "/dandi/validate_upload", body={
                "instance": "dandi-sandbox", "username": "osb-api-recording-nobody", "dandiset_id": "000001",
                "path": "someone-else/" + str(uuid.uuid4()) + "/a.nwb", "blob_id": str(uuid.uuid4()),
            })
            self.call("user resource counts", "GET", "/user-resource-counts")
        finally:
            for workspace_id in reversed(created_workspaces):
                self.call("workspace delete", "DELETE", f"/workspace/{workspace_id}")
                self.call("workspace read deleted", "GET", f"/workspace/{workspace_id}")
            if repository_id:
                self.call("repository delete", "DELETE", f"/osbrepository/{repository_id}")
                self.call("repository read deleted", "GET", f"/osbrepository/{repository_id}")

    def scenario_workflows(self):
        """Specs of workflow kinds the lifecycle does not submit (notebook runs)."""
        listing = self.argo_get(
            f"/workflows/{self.argo_namespace()}",
            **{"listOptions.limit": 500, "fields": "items.metadata.name"},
        )
        runs = sorted(w["metadata"]["name"] for w in listing.get("items") or []
                      if w["metadata"]["name"].startswith("osb-run-notebooks-job"))
        if runs:
            self.exchanges.append({
                "name": "existing notebook run",
                "workflows": [{"name": runs[-1], "spec": self.workflow(runs[-1])["spec"]}],
            })


# ---------------------------------------------------------------------------
# Pseudonymization
# ---------------------------------------------------------------------------

UUID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
SECRET_ENV = re.compile(r"^CH_|SECRET|PASSWORD|TOKEN|KEY", re.IGNORECASE)


def collect_users(node, users):
    """Gather every embedded `user` object."""
    if isinstance(node, dict):
        user = node.get("user")
        if isinstance(user, dict) and user.get("id"):
            users[user["id"]] = user
        for value in node.values():
            collect_users(value, users)
    elif isinstance(node, list):
        for value in node:
            collect_users(value, users)


def rename_users(node, aliases):
    """Replace the personal fields of every embedded `user` object, in place."""
    if isinstance(node, dict):
        user = node.get("user")
        if isinstance(user, dict) and user.get("id") in aliases:
            alias = aliases[user["id"]]
            for field, value in (
                ("email", f"{alias}@example.org"),
                ("username", alias),
                ("first_name", alias.capitalize()),
                ("last_name", "Recorded"),
            ):
                if user.get(field):
                    user[field] = value
        for value in node.values():
            rename_users(value, aliases)
    elif isinstance(node, list):
        for value in node:
            rename_users(value, aliases)


def scrub_workflow(spec):
    """Drop the secrets cloudharness copies into every task's environment."""
    for template in spec.get("templates", []):
        container = template.get("container") or template.get("script")
        if container and container.get("env"):
            container["env"] = [e for e in container["env"] if not SECRET_ENV.search(e["name"])]
    return spec


def pseudonymize(recording, me):
    users = {}
    collect_users(recording, users)

    aliases = {me: "me"}
    for user_id in users:
        aliases.setdefault(user_id, f"user{len(aliases)}")
    # Keycloak ids that appear without a user object (owners, counts keys).
    text = json.dumps(recording)
    for user_id in UUID_RE.findall(text):
        if user_id in aliases:
            continue
        if f'"{user_id}": {{"workspaces"' in text or f'"user_id": "{user_id}"' in text:
            aliases[user_id] = f"user{len(aliases)}"

    rename_users(recording, aliases)

    # Ids are unique strings, so a textual replacement also covers the ones
    # embedded in query strings and asset paths.
    fakes = {
        user_id: str(uuid.uuid5(uuid.NAMESPACE_URL, f"osb-api-recording/{alias}"))
        for user_id, alias in aliases.items()
    }
    text = json.dumps(recording)
    for real, fake in fakes.items():
        text = text.replace(real, fake)
    recording = json.loads(text)

    for exchange in recording["exchanges"]:
        for workflow in exchange.get("workflows") or []:
            scrub_workflow(workflow["spec"])
    recording["users"] = {
        fakes[user_id]: {"alias": alias, "administrator": alias == "me"}
        for user_id, alias in aliases.items()
    }
    recording["me"] = fakes[me]
    return recording


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default=os.environ.get("OSB_URL", "https://www.v2dev.opensourcebrain.org"))
    parser.add_argument("--only", default="browse,repositories,lifecycle,workflows")
    args = parser.parse_args(argv)

    username = os.environ.get("OSB_USERNAME")
    password = os.environ.get("OSB_PASSWORD")
    if not username or not password:
        sys.exit("Set OSB_USERNAME and OSB_PASSWORD (a realm administrator).")

    os.makedirs(RECORDINGS, exist_ok=True)
    for scenario in args.only.split(","):
        recorder = Recorder(args.base, username, password)
        print(f"== {scenario}")
        started = now_iso()
        getattr(recorder, f"scenario_{scenario}")()
        recording = pseudonymize(
            {
                "source": urlsplit(args.base).netloc,
                "recorded_at": started,
                "exchanges": recorder.exchanges,
            },
            recorder.me,
        )
        path = os.path.join(RECORDINGS, f"{scenario}.json")
        with open(path, "w") as handle:
            json.dump(recording, handle, indent=1, sort_keys=False)
            handle.write("\n")
        print(f"   {len(recorder.exchanges)} exchanges -> {os.path.relpath(path)}")


if __name__ == "__main__":
    main()
