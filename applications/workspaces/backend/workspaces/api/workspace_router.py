from typing import Optional

from ninja import File, Router, UploadedFile

from workspaces import models
from workspaces.api.docs import doc_responses
from workspaces.api.security import bearer_auth
from workspaces.exceptions import BadRequest, NotAuthorized, NotFoundError
from workspaces.schema import InlineObject, InlineResponse200, Workspace
from workspaces.services import etl_service, workspace_service
from workspaces.services.auth import keycloak_user_id
from workspaces.utils.images import WORKSPACES_DIR, delete_image, save_image

router = Router()

NOT_FOUND = {404: "The workspace was not found."}


@router.get("", response=InlineResponse200, summary="Used to list all available workspaces.")
def workspace_get(
    request,
    page: int = 1,
    per_page: int = 20,
    q: Optional[str] = None,
    tags: Optional[str] = None,
):
    return workspace_service.search(request, page=page, per_page=per_page, q=q, tags=tags)


@router.post(
    "",
    response={201: Workspace},
    auth=bearer_auth,
    openapi_extra=doc_responses(
        {
            400: "The Workspace already exists.",
            405: "Not allowed to create a new workspace",
        }
    ),
    summary=(
        "Used to save a Workspace to the repository. The user_id (keycloak user id) "
        "will be automatically filled with the current user"
    ),
)
def workspace_post(request, payload: Workspace):
    return 201, workspace_service.create(request, payload)


@router.get(
    "/{id}",
    response=Workspace,
    openapi_extra=doc_responses(NOT_FOUND),
    summary="Used to retrieve a workspace from the repository.",
)
def workspace_id_get(request, id: int):
    workspace = workspace_service.get(request, id)
    # Best effort: a plain read must never fail because of the volume.
    workspace_service.ensure_volume_background(request, workspace)
    return workspace


@router.put(
    "/{id}",
    response=Workspace,
    auth=bearer_auth,
    openapi_extra=doc_responses(NOT_FOUND),
    summary="Update a workspace in the repository.",
)
def workspace_id_put(request, id: int, payload: Workspace):
    return workspace_service.update(request, id, payload)


@router.delete(
    "/{id}",
    response=str,
    auth=bearer_auth,
    openapi_extra=doc_responses(NOT_FOUND),
    summary="Delete a workspace from the repository.",
)
def workspace_id_delete(request, id: int):
    workspace_service.delete(request, id)
    return "Deleted"


@router.post(
    "/{id}/import",
    response=str,
    auth=bearer_auth,
    openapi_extra=doc_responses(
        {404: "The workspace was not found or the thumbnail was not specified"}
    ),
    operation_id="workspaces.controllers.workspace_controller.import_resources",
    summary=(
        "Imports the ResourceOrigins into the Workspace and creates/updates the "
        "workspace resources"
    ),
)
def import_resources(request, id: int, payload: InlineObject = None):
    workspace = workspace_service.get_entity(id)
    if workspace is None:
        raise NotFoundError(f"Workspace with id {id} not found.")

    origins = list(payload.resourceorigins or []) if payload else []
    # An empty body means "rescan the workspace": no copy tasks, just the scan.
    etl_service.copy_origins(id, origins)
    return "Scheduled"


@router.put(
    "/{id}/clone",
    response=Workspace,
    auth=bearer_auth,
    openapi_extra=doc_responses({404: "The workspace was not found"}),
    operation_id="workspaces.controllers.workspace_controller.workspace_clone",
    summary="Clones a workspace",
)
def workspace_clone(request, id: int):
    return workspace_service.clone(request, id)


@router.get(
    "/{id}/open",
    openapi_extra=doc_responses(
        {
            404: "The workspace was not found.",
            503: (
                "The workspace volume is not ready yet. Temporary error, the client "
                "should retry."
            ),
        }
    ),
    operation_id="workspaces.controllers.workspace_controller.open",
    summary="Ensure the workspace volume exists and is ready before opening the workspace.",
)
def workspace_open(request, id: int):
    return workspace_service.open_workspace(request, id)


@router.post(
    "/{id}/thumbnail",
    response=str,
    auth=bearer_auth,
    openapi_extra=doc_responses(
        {404: "The workspace was not found or the thumbnail was not specified"}
    ),
    operation_id="workspaces.controllers.workspace_controller.setthumbnail",
    summary="Sets the thumbnail of the workspace.",
)
def workspace_setthumbnail(request, id: int, thumbNail: UploadedFile = File(None)):
    workspace = workspace_service.get_entity(id)
    if workspace is None:
        raise NotFoundError(f"Workspace with id {id} not found.")
    if not thumbNail:
        raise NotFoundError("Thumbnail is not specified.")
    if not workspace_service.can_write(workspace, keycloak_user_id(request)):
        raise NotAuthorized("Access to the requested resources not authorized")

    workspace.thumbnail = save_image(
        id, thumbNail, dirname=WORKSPACES_DIR, filename_base="thumbnail"
    )
    workspace.save(update_fields=["thumbnail"])
    return "Saved"


@router.post(
    "/{id}/gallery",
    response=str,
    auth=bearer_auth,
    openapi_extra=doc_responses(
        {404: "The workspace was not found or the image was not specified"}
    ),
    operation_id="workspaces.controllers.workspace_controller.addimage",
    summary="Adds and image to the workspace.",
)
def addimage(request, id: int, image: UploadedFile = File(None)):
    workspace = workspace_service.get_entity(id)
    if workspace is None:
        raise NotFoundError(f"Workspace with id {id} not found.")
    if not image:
        raise BadRequest("Workspace Image is not specified.")
    if not workspace_service.can_write(workspace, keycloak_user_id(request)):
        raise NotAuthorized("Access to the requested resources not authorized")

    saved_filename = save_image(id, image, dirname=WORKSPACES_DIR)
    models.WorkspaceImage.objects.create(image=saved_filename, workspace=workspace)
    return "Saved"


@router.delete(
    "/{id}/gallery/{image_id}",
    response=str,
    auth=bearer_auth,
    openapi_extra=doc_responses(NOT_FOUND),
    summary="Delete a Workspace Image from the workspace.",
)
def delimage(request, id: int, image_id: int):
    workspace = workspace_service.get_entity(id)
    if workspace is None:
        raise NotFoundError(f"Workspace with id {id} not found.")

    image = models.WorkspaceImage.objects.filter(id=image_id).first()
    if image is None:
        raise NotFoundError(f"Workspace Image with id {image_id} not found.")
    if image.workspace_id != id:
        raise BadRequest(
            f"Workspace Image Id {image_id} doesn't belong to Workspace {id}."
        )
    if not workspace_service.can_write(workspace, keycloak_user_id(request)):
        raise NotAuthorized("Access to the requested resources not authorized")

    path = image.image
    image.delete()
    delete_image(path)
    return "Deleted"
