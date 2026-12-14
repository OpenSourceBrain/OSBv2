"""``POST /workspace/{id}/run``: checks, permissions, concurrency."""

from workspaces.tests.config import cloudharness_config
from workspaces.tests.utils import ADMIN_KC_ID, ApiTestCase, make_user, make_workspace
from workspaces.tests.workflows import captured_workflows, running_workflow

OWNER = "owner-kc-id"
OTHER = "other-kc-id"


def run_request(**overrides):
    body = {
        "repo": {"dir": "run-1/repo-main"},
        "notebooks": ["notebooks/a.ipynb", "notebooks/b.ipynb"],
        "output_dir": "outputs",
        "results": {"notebooks": "run-1/notebooks", "log": "run-1/run.log"},
    }
    body.update(overrides)
    return body


class RunApiTest(ApiTestCase):
    stub_workflows = False

    def setUp(self):
        super().setUp()
        config = cloudharness_config()
        self.config = config.__enter__()
        self.addCleanup(config.__exit__, None, None, None)
        self.owner = make_user(OWNER)
        self.other = make_user(OTHER)
        self.workspace = make_workspace(user_id=OWNER)

    def run_as(self, user, body=None, workspace_id=None, running=()):
        with captured_workflows(running=running) as submitted:
            response = self.post(
                f"/workspace/{workspace_id or self.workspace.id}/run", json=body or run_request(), user=user
            )
        return response, submitted

    def env_of(self, workflow):
        task = next(t for t in workflow["spec"]["templates"] if t["name"].startswith("run-notebooks"))
        return {e["name"]: e.get("value") for e in task["container"]["env"]}, task

    # -- success -----------------------------------------------------------

    def test_the_owner_starts_a_run(self):
        response, submitted = self.run_as(self.owner)
        self.assertEqual(response.status_code, 202, response.content)
        self.assertEqual(len(submitted), 1)
        self.assertEqual(response.json()["workflow"], "osb-run-notebooks-job00001")

        env, task = self.env_of(submitted[0])
        self.assertEqual(env["repo_dir"], "run-1/repo-main")
        self.assertEqual(env["project_dir"], "run-1")
        self.assertEqual(env["notebooks"], "notebooks/a.ipynb\nnotebooks/b.ipynb")
        self.assertEqual(env["shared_directory"], f"workspace-{self.workspace.id}:/project_download:rwx")
        # Defaults to OSB's JupyterLab, sized by the owner's lab quotas.
        self.assertIn("/jupyterlab:", task["container"]["image"])
        self.assertEqual(
            task["container"]["resources"],
            {"requests": {"cpu": "0.2", "memory": "0.5G"}, "limits": {"cpu": "1", "memory": "1G"}},
        )
        # Third-party code: no secrets, no cluster credentials.
        self.assertFalse([name for name in env if name.startswith("CH_")])
        mounts = {m["name"] for m in task["container"]["volumeMounts"]}
        self.assertNotIn("cloudharness-kc-accounts", mounts)
        self.assertNotIn("cloudharness-allvalues", mounts)
        self.assertIn("no-service-account-token", mounts)
        # The workspace is rescanned however the run ends.
        self.assertTrue(submitted[0]["spec"]["onExit"].startswith("workspaces-scan-workspace"))

    def test_optional_fields_reach_the_task(self):
        body = run_request(
            setup={"requirements": "requirements.txt", "python_path": ["src", "lib"], "install": ["setup.py"]},
            input_dir="inputs",
            image="netpyne",
        )
        response, submitted = self.run_as(self.owner, body)
        self.assertEqual(response.status_code, 202, response.content)
        env, task = self.env_of(submitted[0])
        self.assertEqual(env["python_path"], "src\nlib")
        self.assertEqual(env["install"], "setup.py")
        self.assertEqual(env["input_dir"], "inputs")
        self.assertIn("/netpyne:", task["container"]["image"])

    def test_an_image_from_a_trusted_registry_is_allowed(self):
        response, submitted = self.run_as(self.owner, run_request(image="gcr.io/metacellllc/custom:1"))
        self.assertEqual(response.status_code, 202, response.content)
        self.assertEqual(self.env_of(submitted[0])[1]["container"]["image"], "gcr.io/metacellllc/custom:1")

    def test_without_jupyterlab_the_minimal_image_is_used(self):
        del self.config["apps"]["jupyterlab"]
        response, submitted = self.run_as(self.owner)
        self.assertEqual(response.status_code, 202, response.content)
        self.assertIn("jupyterlab-minimal", self.env_of(submitted[0])[1]["container"]["image"])

    # -- refused -----------------------------------------------------------

    def test_paths_must_stay_inside_the_workspace(self):
        cases = {
            "absolute": run_request(repo={"dir": "/etc/repo"}),
            "parent": run_request(repo={"dir": "run/../../repo"}),
            "newline": run_request(output_dir="out\nside"),
            "backslash": run_request(output_dir="out\\side"),
            "not a notebook": run_request(notebooks=["script.py"]),
            "no folder for the run": run_request(repo={"dir": "repo"}),
            "bad install": run_request(setup={"install": ["install.sh"]}),
            "dot": run_request(results={"notebooks": ".", "log": "run.log"}),
        }
        for case, body in cases.items():
            with self.subTest(case):
                response, submitted = self.run_as(self.owner, body)
                self.assertEqual(response.status_code, 400, response.content)
                self.assertEqual(submitted, [])

    def test_an_untrusted_image_is_refused(self):
        response, submitted = self.run_as(self.owner, run_request(image="docker.io/library/python:3"))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json(),
            "image must be a workspace application (jupyterlab, netpyne, nwb-explorer) "
            "or an image under gcr.io/metacellllc/",
        )

    def test_an_incomplete_request_is_a_400(self):
        response, submitted = self.run_as(self.owner, {"notebooks": []})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["title"], "Bad Request")

    def test_anonymous_callers_are_refused(self):
        response = self.client_api.post(f"/workspace/{self.workspace.id}/run", json=run_request())
        self.assertEqual(response.status_code, 401)

    def test_a_missing_workspace_is_a_404(self):
        response, _ = self.run_as(self.owner, workspace_id=999)
        self.assertEqual(response.status_code, 404)

    def test_only_the_owner_may_run_not_even_an_administrator(self):
        self.administrators = (ADMIN_KC_ID,)
        for user in (self.other, make_user(ADMIN_KC_ID)):
            with self.subTest(user.username):
                response, submitted = self.run_as(user)
                self.assertEqual(response.status_code, 403)
                self.assertEqual(submitted, [])

    def test_one_run_at_a_time_per_workspace(self):
        busy = running_workflow(self.workspace.id, name="osb-run-notebooks-jobaaaaa")
        response, submitted = self.run_as(self.owner, running=[busy])
        self.assertEqual(response.status_code, 409)
        self.assertEqual(submitted, [])

    def test_runs_are_limited_by_the_owners_open_workspaces_quota(self):
        others = [make_workspace(user_id=OWNER, name=f"ws{i}") for i in range(3)]
        busy = [running_workflow(w.id, name=f"osb-run-notebooks-job{w.id:05d}") for w in others]
        response, submitted = self.run_as(self.owner, running=busy)
        self.assertEqual(response.status_code, 409)
        self.assertIn("At most 3", response.json())

        # Imports and other users' runs do not count.
        busy = [running_workflow(others[0].id, name="osb-copy-tasks-jobaaaaa")] + [
            running_workflow(make_workspace(user_id=OTHER).id, name="osb-run-notebooks-jobbbbbb")
        ]
        response, submitted = self.run_as(self.owner, running=busy)
        self.assertEqual(response.status_code, 202, response.content)
