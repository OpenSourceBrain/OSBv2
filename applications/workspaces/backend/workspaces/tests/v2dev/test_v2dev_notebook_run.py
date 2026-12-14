"""A notebook run, held to the workflow the Flask application submitted on v2dev.

``recordings/workflows.json`` holds the spec of a notebook run Argo received on
v2dev. The run's request is not part of the recording, but every field of it
reached the run task's environment, so it is rebuilt from there, submitted to
the Django application by the workspace's owner, and the workflow it submits
must be the recorded one.
"""

import re

from workspaces import models
from workspaces.tests.config import cloudharness_config
from workspaces.tests.v2dev.replay import ReplayTestCase, differences, load
from workspaces.tests.workflows import captured_workflows, signature

RECORDING = load("workflows")
RUN = next(e for e in RECORDING["exchanges"] if e["name"] == "existing notebook run")["workflows"][0]


def _quantity(value):
    """Kubernetes quantities in one unit: "200m" == "0.2", "500M" == "0.5G"."""
    match = re.fullmatch(r"([0-9.]+)([a-zA-Z]*)", str(value))
    number, unit = float(match.group(1)), match.group(2)
    scale = {"": 1, "m": 1e-3, "k": 1e3, "M": 1e6, "G": 1e9, "Ki": 2**10, "Mi": 2**20, "Gi": 2**30}[unit]
    return round(number * scale, 6)


def _normalized(spec):
    result = signature(spec)
    for template in result["templates"].values():
        resources = template.get("resources") or {}
        template["resources"] = {
            kind: {name: _quantity(value) for name, value in amounts.items()}
            for kind, amounts in resources.items()
        }
    return result


def _request_from(spec):
    """The run request, read back from the run task's environment."""
    task = next(t for t in spec["templates"] if t["name"].startswith("run-notebooks"))
    env = {e["name"]: e.get("value", "") for e in task["container"]["env"]}
    lines = lambda name: [line for line in env.get(name, "").split("\n") if line]  # noqa: E731
    return {
        "repo": {"dir": env["repo_dir"]},
        "setup": {
            "requirements": env.get("requirements"),
            "python_path": lines("python_path"),
            "install": lines("install"),
        },
        "notebooks": lines("notebooks"),
        "input_dir": env.get("input_dir"),
        "output_dir": env["output_dir"],
        "results": {"notebooks": env["executed_notebooks_dir"], "log": env["log_file"]},
    }


class NotebookRunReplayTest(ReplayTestCase):
    recording_name = "workflows"
    stub_workflows = False

    def setUp(self):
        super().setUp()
        config = cloudharness_config()
        config.__enter__()
        self.addCleanup(config.__exit__, None, None, None)

        labels = RUN["spec"]["templates"][0]["metadata"]["labels"]
        self.workspace = models.Workspace.objects.create(
            id=int(labels["workspace"]), name="runs", description="runs", user_id=RECORDING["me"]
        )

    def test_the_run_submits_the_recorded_workflow(self):
        request = _request_from(RUN["spec"])
        with captured_workflows() as submitted:
            response = self.client_api.post(
                f"/workspace/{self.workspace.id}/run",
                json=request,
                user=self.me,
                headers={"Authorization": "Bearer test-token"},
            )
        self.assertEqual(response.status_code, 202, response.content)
        self.assertTrue(response.json()["workflow"].startswith("osb-run-notebooks-job"))
        self.assertEqual(len(submitted), 1)

        found = differences(_normalized(RUN["spec"]), _normalized(submitted[0]["spec"]))
        self.assertFalse(found, "\n".join(found))

    def test_a_run_in_progress_blocks_another(self):
        from workspaces.tests.workflows import running_workflow

        request = _request_from(RUN["spec"])
        busy = running_workflow(self.workspace.id, name="osb-run-notebooks-jobabcde")
        with captured_workflows(running=[busy]) as submitted:
            response = self.client_api.post(
                f"/workspace/{self.workspace.id}/run",
                json=request,
                user=self.me,
                headers={"Authorization": "Bearer test-token"},
            )
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(submitted, [])
