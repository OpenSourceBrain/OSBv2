"""Notebook runs: ``POST /workspace/{id}/run``.

The request is checked here, then handed to ``workflow_service.run_notebooks``,
which submits the Argo workflow. Every path in the request is joined onto the
workspace volume's root inside the run pod, so each one must stay inside it.
"""

import posixpath

from cloudharness import log as logger
from cloudharness.utils.config import CloudharnessConfig

from workspaces.exceptions import BadRequest, Conflict, Forbidden, NotFoundError
from workspaces.schema import WorkspaceRunRequest, WorkspaceRunSetup
from workspaces.services import workflow_service
from workspaces.services.quota_service import (
    get_max_concurrent_notebook_runs,
    get_notebook_run_resources,
)

# Without an image in the request, runs use OSB's JupyterLab, the environment
# users get in their workspaces. A deployment without it (a local one: it isn't
# built there) uses the minimal one.
DEFAULT_NOTEBOOK_RUN_IMAGE = "jupyterlab"
MINIMAL_NOTEBOOK_RUN_IMAGE = "jupyterlab-minimal"


class InvalidRun(BadRequest):
    """The request names a path outside the workspace, or an image not allowed."""


def check_relative_path(name: str, value: str) -> str:
    """Paths are joined onto the volume root in the run pod, so they must stay inside it."""
    # No newlines either: lists reach the run task one path per line.
    if not value or value.startswith("/") or any(c in value for c in "\\\0\n\r"):
        raise InvalidRun(f"{name} must be a path relative to the workspace root")
    if ".." in value.split("/"):
        raise InvalidRun(f"{name} must not contain '..'")
    normalized = posixpath.normpath(value)
    if normalized in (".", ""):
        raise InvalidRun(f"{name} must name a file or folder")
    return normalized


def check_notebook(value: str) -> str:
    notebook = check_relative_path("notebooks", value)
    if not notebook.endswith(".ipynb"):
        raise InvalidRun("notebooks must list .ipynb files")
    return notebook


def check_install(value: str) -> str:
    candidate = check_relative_path("install", value)
    if not candidate.endswith((".py", "pyproject.toml")):
        raise InvalidRun("install must list .py files or pyproject.toml")
    return candidate


def get_notebook_run_image_registries() -> list:
    """Registries a run's image may come from, besides OSB's workspace applications.

    ``notebook_run_image_registries`` in the application's values.yaml.
    """
    registries = CloudharnessConfig.get_configuration()["apps"]["workspaces"].get(
        "notebook_run_image_registries"
    )
    return [registry.rstrip("/") + "/" for registry in registries or [] if registry]


def get_notebook_run_image(requested) -> str:
    """The image the notebooks run in.

    Without one requested, the default. Otherwise the requested one, if allowed:
    a workspace application deployed here (one JupyterHub runs) or an image from
    ``notebook_run_image_registries``.
    """
    if requested is None:
        deployed = {app["name"] for app in CloudharnessConfig.get_applications().values()}
        if DEFAULT_NOTEBOOK_RUN_IMAGE in deployed:
            return DEFAULT_NOTEBOOK_RUN_IMAGE
        return MINIMAL_NOTEBOOK_RUN_IMAGE
    workspace_apps = {
        app["name"] for app in CloudharnessConfig.get_application_by_filter(harness__jupyterhub=True)
    }
    registries = get_notebook_run_image_registries()
    if requested in workspace_apps or any(requested.startswith(registry) for registry in registries):
        return requested
    raise InvalidRun(
        f"image must be a workspace application ({', '.join(sorted(workspace_apps))})"
        f" or an image under {' or '.join(registries) or '(no registry configured)'}"
    )


def check_request(request: WorkspaceRunRequest) -> dict:
    """The run as the workflow takes it, every path checked. Raises ``InvalidRun``."""
    setup = request.setup or WorkspaceRunSetup()
    run = {
        "repo_dir": check_relative_path("repo.dir", request.repo.dir),
        "notebooks": [check_notebook(notebook) for notebook in request.notebooks or []],
        "requirements": check_relative_path("setup.requirements", setup.requirements)
        if setup.requirements
        else None,
        "python_path": [
            check_relative_path("setup.python_path", folder) for folder in setup.python_path or []
        ],
        "install": [check_install(candidate) for candidate in setup.install or []],
        "input_dir": check_relative_path("input_dir", request.input_dir) if request.input_dir else None,
        "output_dir": check_relative_path("output_dir", request.output_dir),
        "executed_notebooks_dir": check_relative_path("results.notebooks", request.results.notebooks),
        "log_file": check_relative_path("results.log", request.results.log),
        "image": get_notebook_run_image(request.image),
    }
    if not run["notebooks"]:
        raise InvalidRun("notebooks must list at least one notebook")
    # The notebooks' project is the folder the repository was imported into (the
    # run's folder): the run copies the repository's files there. Never the
    # whole workspace.
    run["project_dir"] = posixpath.dirname(run["repo_dir"])
    if not run["project_dir"]:
        raise InvalidRun(
            "repo.dir must be inside a folder (the run's), not at the workspace's top level"
        )
    return run


def check_no_concurrent_run(workspace):
    """Refuse a run while the workspace has one in progress, or its owner has as
    many in progress as quota-ws-open allows."""
    from workspaces import models

    running = workflow_service.get_notebook_run_workspaces()
    if workspace.id in running:
        raise Conflict("A notebook run is already in progress in this workspace")
    owners = dict(
        models.Workspace.objects.filter(id__in=set(running)).values_list("id", "user_id")
    )
    # A deleted workspace's run counts for nobody.
    concurrent = sum(1 for ws_id in running if owners.get(ws_id) == workspace.user_id)
    max_runs = get_max_concurrent_notebook_runs(workspace.user_id)
    if concurrent >= max_runs:
        raise Conflict(f"At most {max_runs} notebook runs can be in progress at once")


def run_notebooks(workspace_id, request: WorkspaceRunRequest, user_id) -> str:
    """Check the run, then submit it; returns the workflow name."""
    from workspaces import models

    # The request is checked first: a malformed run is a 400 whoever asks.
    run = check_request(request)

    workspace = models.Workspace.objects.filter(id=workspace_id).first()
    if workspace is None:
        raise NotFoundError(f"Workspace with id {workspace_id} not found.")
    # Owner only: unlike a read, being an administrator or the workspace being
    # public is not enough to execute code in it.
    if workspace.user_id != user_id:
        raise Forbidden("Only the workspace's owner may run notebooks in it")
    check_no_concurrent_run(workspace)

    # Third-party code: the run's pod is sized by the owner's quotas, as their
    # lab pod is.
    run["resources"] = get_notebook_run_resources(workspace.user_id)
    run_id = workflow_service.run_notebooks(workspace.id, run)
    logger.info(
        "Submitted notebook run %s in workspace %s: %d notebooks from %s, image %s",
        run_id, workspace.id, len(run["notebooks"]), run["repo_dir"], run["image"],
    )
    return run_id
