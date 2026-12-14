import posixpath
from typing import List

from cloudharness import log as logger

from workspaces.schema import ResourceOrigin, ResourceStatus, WorkspaceResource
from workspaces.services import osbrepository_adapters
from workspaces.services import workflow_service as workflow
from workspaces.utils import get_pvc_name


def copy_origins(workspace_id, origins: List[ResourceOrigin], folder: str = ""):
    """Schedule the import of the given origins into a workspace.

    Download origins go into ``folder`` (relative to the volume root; the volume
    root when empty), where a zip is also unpacked.
    """
    copy_tasks = []

    osbrepository_id = origins[0].osbrepository_id if origins else None

    if osbrepository_id:
        # Origins coming from an OSB repository are copied by the adapter's
        # provider-specific task(s).
        task = osbrepository_adapters.create_copy_task(
            workspace_id=workspace_id,
            osbrepository_id=osbrepository_id,
            origins=origins,
        )
        if isinstance(task, list):
            copy_tasks.extend(task)
        else:
            copy_tasks.append(task)
    else:
        for origin in origins:
            copy_tasks.append(
                workflow.create_copy_task(
                    workspace_id=workspace_id,
                    folder=folder,
                    path=origin.path,
                )
            )
    workflow.run_copy_tasks(workspace_id, copy_tasks)


def copy_workspace_resource(workspace_resource: WorkspaceResource):
    if workspace_resource.status == ResourceStatus.p and workspace_resource.origin:
        workspace_resource.origin.name = (
            workspace_resource.origin.name or workspace_resource.name
        )
        copy_origins(
            workspace_resource.workspace_id,
            (workspace_resource.origin,),
            folder=resource_folder(workspace_resource.path),
        )


def resource_folder(path) -> str:
    """The folder of the resource's ``path`` on the volume ("" for the root)."""
    folder = posixpath.dirname(path or "")
    if not folder or folder.startswith("/") or ".." in folder.split("/"):
        return ""
    return posixpath.normpath(folder)


def delete_workspace_resource(workspace_resource: WorkspaceResource):
    try:
        pvc_name = get_pvc_name(workspace_resource.workspace_id)
        workflow.delete_resource(
            workspace_resource=workspace_resource,
            pvc_name=pvc_name,
            resource_path=workspace_resource.path,
        )
    except Exception:
        logger.error(
            "An error occurred while deleting resource from the workspace",
            exc_info=True,
        )
        return None
    return True
