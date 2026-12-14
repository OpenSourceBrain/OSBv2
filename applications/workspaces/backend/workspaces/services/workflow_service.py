import uuid

from cloudharness import log as logger

from workspaces.utils import get_pvc_name

UPDATE_WORKSPACES_RESOURCE_QUEUE = "osb-update-workspace-resources"

try:
    from cloudharness.workflows import operations, tasks
    from cloudharness.workflows.argo_service import get_workflows
except Exception as e:
    logger.error(
        "Cannot start workflows module. Probably this is related some problem "
        "with the kubectl configuration",
        e,
    )

ttl_strategy: dict = {
    "secondsAfterCompletion": 60 * 60,
    "secondsAfterSuccess": 60 * 20,
    "secondsAfterFailure": 60 * 60 * 24 * 7,  # one week
}


def delete_resource(workspace_resource, pvc_name, resource_path: str):
    logger.info(
        f"Delete workspace resource with id: {workspace_resource.id}, path: {resource_path}"
    )
    shared_directory = f"{pvc_name}:/project_download"

    delete_task = tasks.CommandBasedTask(
        name="osb-delete-resource",
        command=["rm", "-Rf", "project_download/" + resource_path],
    )
    scan_task = create_scan_task(workspace_resource.workspace_id)

    op = operations.PipelineOperation(
        basename="osb-delete-resource-job",
        tasks=(delete_task, scan_task),
        shared_directory=shared_directory,
        ttl_strategy=ttl_strategy,
        pod_context=operations.PodExecutionContext(
            "workspace", workspace_resource.workspace_id, True
        ),
    )
    op.execute()


def run_copy_tasks(workspace_id, copy_tasks):
    """Run the copy tasks in parallel, then scan the workspace.

    With no copy tasks (the portal's "refresh resources") only the scan runs: an
    empty step group is rejected by Argo ("steps[0] in body must be of type
    array"), which made every refresh fail in the Flask application.
    """
    pvc_name = get_pvc_name(workspace_id)
    shared_directory = f"{pvc_name}:/project_download:rwx"
    task_groups = [group for group in (tuple(copy_tasks), (create_scan_task(workspace_id),)) if group]
    op = operations.SimpleDagOperation(
        "osb-copy-tasks-job",
        *task_groups,
        shared_directory=shared_directory,
        ttl_strategy=ttl_strategy,
        pod_context=operations.PodExecutionContext(
            "workspace", workspace_id, required=True
        ),
    )
    op.execute()


def create_task(image_name, workspace_id, **kwargs):
    pvc_name = get_pvc_name(workspace_id)
    shared_directory = f"{pvc_name}:/project_download:rwx"
    return tasks.CustomTask(
        name=f"{image_name}-{str(uuid.uuid4())[:8]}",
        image_name=image_name,
        shared_directory=shared_directory,
        workspace_id=workspace_id,
        **kwargs,
    )


def create_copy_task(
    workspace_id, folder, image_name="workflows-extract-download", **kwargs
):
    if not kwargs.get("url", None):
        kwargs["url"] = kwargs["path"]
    return create_task(
        image_name=image_name,
        workspace_id=workspace_id,
        folder=folder or "",
        **kwargs,
    )


def create_scan_task(workspace_id, **kwargs):
    return create_task(
        image_name="workspaces-scan-workspace",
        workspace_id=workspace_id,
        queue=UPDATE_WORKSPACES_RESOURCE_QUEUE,
        **kwargs,
    )


def clone_workspaces_content(source_ws_id, dest_ws_id):
    source_pvc_name = get_pvc_name(source_ws_id)
    dest_pvc_name = get_pvc_name(dest_ws_id)
    source_volume = f"{source_pvc_name}:/source"
    dest_volume = f"{dest_pvc_name}:/project_download:rwx"

    copy_task = tasks.BashTask(
        name="clone-workspace-data",
        source="sleep 1 && cp -R /source/* /project_download && chown -R 1000:1000 /project_download",
    )

    scan_task = create_scan_task(dest_ws_id)

    op = operations.PipelineOperation(
        basename="osb-clone-workspace-job",
        tasks=(copy_task, scan_task),
        ttl_strategy=ttl_strategy,
        pod_context=operations.PodExecutionContext("workspace", dest_ws_id, True),
    )
    op.volumes = (source_volume, dest_volume)
    op.execute()


# ---------------------------------------------------------------------------
# Notebook runs
# ---------------------------------------------------------------------------
# A run executes the notebooks it is given, in order, with papermill in an Argo
# pod that mounts the workspace volume. Submitted like the copy tasks, with the
# same `workspace` pod context: next to the workspace's lab pod if one runs, and
# without one otherwise.
#
# The pod runs in the image the request names (OSB's JupyterLab without one; see
# the run endpoint), so the notebooks get its environment. The script that runs
# them, run.sh, isn't in that image but mounted from the workspaces-run-notebooks
# ConfigMap (deploy/templates/run-notebook-configmap.yaml).

RUN_NOTEBOOKS_BASENAME = "osb-run-notebooks-job"
RUN_NOTEBOOKS_SCRIPT_VOLUME = "run-notebooks-script"
RUN_NOTEBOOKS_SCRIPT_CONFIGMAP = "workspaces-run-notebooks"
RUN_NOTEBOOKS_SCRIPT_DIR = "/opt/run-notebooks"
# An empty folder over the service account token's path, in the run's container only.
NO_TOKEN_VOLUME = "no-service-account-token"
SERVICE_ACCOUNT_TOKEN_DIR = "/var/run/secrets/kubernetes.io/serviceaccount"


def _pipeline_scanned_on_exit_class():
    """Defined lazily: the workflows module may be unavailable outside a cluster."""

    class PipelineScannedOnExit(operations.PipelineOperation):
        """A pipeline whose workspace scan is Argo's exit handler: it runs however
        the pipeline ended (failed, or its pod killed, included), and the workflow
        keeps the pipeline's own phase."""

        def __init__(self, basename, tasks, scan_task, *args, **kwargs):
            self.scan_task = scan_task
            super().__init__(basename, tasks, *args, **kwargs)

        def task_list(self):
            # Listed with the tasks (not a step of the pipeline) so its template is
            # defined and gets the shared directory's volume and
            # `shared_directory` variable like theirs.
            return list(self.tasks) + [self.scan_task]

        def spec(self):
            spec = super().spec()
            spec["onExit"] = self.scan_task.instance()["template"]
            return spec

    class RunNotebooksPipeline(PipelineScannedOnExit):
        # The workflow declares the volumes its tasks mount; CloudHarness only
        # adds its own and PVCs.
        def spec(self):
            spec = super().spec()
            spec["volumes"] += [
                {"name": RUN_NOTEBOOKS_SCRIPT_VOLUME, "configMap": {"name": RUN_NOTEBOOKS_SCRIPT_CONFIGMAP}},
                {"name": NO_TOKEN_VOLUME, "emptyDir": {}},
            ]
            return spec

    class RunNotebooksTask(tasks.CustomTask):
        # Third-party code runs here: leave out the Keycloak secret and allvalues
        # mounts CloudHarness adds to every task (a mounted file can't be hidden
        # from inside the pod). Mount run.sh instead.
        def cloudharness_configmap_spec(self):
            return [
                m for m in super().cloudharness_configmap_spec()
                if m["name"] not in ("cloudharness-kc-accounts", "cloudharness-allvalues")
            ] + [
                {"name": RUN_NOTEBOOKS_SCRIPT_VOLUME, "mountPath": RUN_NOTEBOOKS_SCRIPT_DIR, "readOnly": True},
                # No service account token either (argo-workflows is
                # cluster-admin): with a folder at its path, Kubernetes doesn't
                # mount it in this container. Argo's wait container keeps its own.
                {"name": NO_TOKEN_VOLUME, "mountPath": SERVICE_ACCOUNT_TOKEN_DIR, "readOnly": True},
            ]

        @property
        def envs(self):
            # Nor the CH_* variables CloudHarness copies from the workspaces server
            # into every task, with CH_SECRET and CH_ACCOUNTS_CLIENT_SECRET among
            # them: clearing them in run.sh isn't enough, as the repository's code
            # can read run.sh's environment (/proc). run.sh needs none of them.
            return [env for env in super().envs if not env["name"].startswith("CH_")]

    return PipelineScannedOnExit, RunNotebooksPipeline, RunNotebooksTask


def get_notebook_run_workspaces() -> list:
    """The workspace id of each notebook run in progress, one per run.

    A run submitted a moment ago may not be listed yet.
    """
    workspace_ids = []
    for phase in ("Pending", "Running"):
        for workflow in get_workflows(status=phase, limit=9999).items:
            if workflow.name.startswith(RUN_NOTEBOOKS_BASENAME):
                labels = workflow.raw.spec.templates[0].metadata.labels or {}
                if labels.get("workspace", "").strip().isdigit():
                    workspace_ids.append(int(labels["workspace"]))
    return workspace_ids


def run_notebooks(workspace_id, run: dict) -> str:
    """Submit a notebook run and return at once with the workflow name (the run id).

    ``run`` holds the checked request (see ``services.run_service``); paths are the
    caller's.
    """
    _, RunNotebooksPipeline, RunNotebooksTask = _pipeline_scanned_on_exit_class()

    # Lists go one path per line (the request check rejects newlines in paths).
    env = {
        "repo_dir": run["repo_dir"],
        "project_dir": run["project_dir"],
        "notebooks": "\n".join(run["notebooks"]),
        "executed_notebooks_dir": run["executed_notebooks_dir"],
        "log_file": run["log_file"],
        "requirements": run["requirements"],
        "python_path": "\n".join(run["python_path"]),
        "install": "\n".join(run["install"]),
        "input_dir": run["input_dir"],
        "output_dir": run["output_dir"],
    }
    task = RunNotebooksTask(
        name=f"run-notebooks-{str(uuid.uuid4())[:8]}",
        # an application's name (its image as built here) or an image reference
        image_name=run["image"],
        command=["bash", f"{RUN_NOTEBOOKS_SCRIPT_DIR}/run.sh"],
        retry_limit=0,  # notebooks aren't safe to re-run blindly
        resources=run["resources"],  # the owner's quotas
        run_id="{{workflow.name}}",  # filled in by Argo; run.sh logs it
        **{name: value for name, value in env.items() if value},
    )
    op = RunNotebooksPipeline(
        basename=RUN_NOTEBOOKS_BASENAME,
        tasks=(task,),
        # Then rescan, as the copy workflows do, so the workspace's resources list
        # the executed notebooks (in notebooks/ or notebooks.failed/); on exit, so
        # a failed run is rescanned too.
        scan_task=create_scan_task(workspace_id),
        shared_directory=f"{get_pvc_name(workspace_id)}:/project_download:rwx",
        ttl_strategy=ttl_strategy,
        pod_context=operations.PodExecutionContext("workspace", workspace_id, required=True),
    )
    return op.execute().name


def get_workspace_workflows(ws_id):
    """Running import workflows of a workspace, identified by their pod label."""
    try:
        return [
            w
            for w in get_workflows(status="Running", limit=9999).items
            if w.status == "Running"
            and w.raw.spec.templates[0].metadata.labels.get("workspace").strip()
            == str(ws_id)
        ]
    except AttributeError:
        return []
    except Exception:
        logger.exception("Error listing workflows for workspace %s", ws_id)
        return []


def delete_workspace_workflows(ws_id):
    from cloudharness.workflows.argo_service import delete_workflow

    for workflow in get_workspace_workflows(ws_id):
        try:
            delete_workflow(workflow.name)
        except Exception:
            logger.warning("Could not delete workflow %s", workflow.name, exc_info=True)
