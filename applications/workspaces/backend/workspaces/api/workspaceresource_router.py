from ninja import Router

from workspaces.api.docs import doc_responses, no_content
from workspaces.api.security import bearer_auth
from workspaces.exceptions import NotAuthorized
from workspaces.schema import WorkspaceResource
from workspaces.services import workspace_resource_service, workspace_service
from workspaces.services.auth import keycloak_user_id

router = Router()

NOT_FOUND = {404: "The WorkspaceResource was not found."}


def _authorize_read(request, resource):
    """A resource is readable when its workspace is."""
    workspace = workspace_service.get_entity(resource.workspace_id)
    if not workspace_service.is_authorized(workspace, keycloak_user_id(request)):
        raise NotAuthorized("Access to the requested resources not authorized")
    return workspace


def _authorize_write(request, resource):
    workspace = workspace_service.get_entity(resource.workspace_id)
    if not workspace_service.can_write(workspace, keycloak_user_id(request)):
        raise NotAuthorized("Access to the requested resources not authorized")
    return workspace


@router.post(
    "",
    response={201: WorkspaceResource},
    auth=bearer_auth,
    openapi_extra=doc_responses({400: "The WorkspaceResource already exists."}),
    summary="Used to save a WorkspaceResource to the repository.",
)
def workspaceresource_post(request, payload: WorkspaceResource):
    if payload.workspace_id is not None:
        workspace = workspace_service.get_entity(payload.workspace_id)
        if not workspace_service.can_write(workspace, keycloak_user_id(request)):
            raise NotAuthorized("Access to the requested resources not authorized")

    resource = workspace_resource_service.create(payload)
    workspace_resource_service.handle_resource_data(resource)
    return 201, workspace_resource_service.to_dto(resource)


@router.get(
    "/{id}",
    response=WorkspaceResource,
    auth=bearer_auth,
    openapi_extra=doc_responses(NOT_FOUND),
    summary="Used to retrieve a WorkspaceResource.",
)
def workspaceresource_id_get(request, id: int):
    resource = workspace_resource_service.get(id)
    _authorize_read(request, resource)
    return workspace_resource_service.to_dto(resource)


@router.put(
    "/{id}",
    response=WorkspaceResource,
    auth=bearer_auth,
    openapi_extra=doc_responses(NOT_FOUND),
    summary="Update the WorkspaceResource.",
)
def workspaceresource_id_put(request, id: int, payload: WorkspaceResource):
    resource = workspace_resource_service.get(id)
    _authorize_write(request, resource)
    return workspace_resource_service.to_dto(
        workspace_resource_service.update(id, payload)
    )


@router.delete(
    "/{id}",
    response={204: None},
    auth=bearer_auth,
    openapi_extra=doc_responses(NOT_FOUND),
    summary="Delete a WorkspaceResource.",
)
def workspaceresource_id_delete(request, id: int):
    resource = workspace_resource_service.get(id)
    _authorize_write(request, resource)
    workspace_resource_service.delete(id)
    return no_content()


@router.get(
    "/{id}/open",
    response=str,
    auth=bearer_auth,
    openapi_extra=doc_responses(NOT_FOUND),
    operation_id="workspaces.controllers.workspace_resource_controller.open",
    summary=(
        "Used to register a WorkspaceResource open action. The WorkspaceResource "
        "timestamp last open will be updated"
    ),
)
def workspaceresource_open(request, id: int):
    # Opening records the workspace's last opened resource; the Flask app let
    # anyone do so on any workspace, private ones included.
    _authorize_read(request, workspace_resource_service.get(id))
    workspace_resource_service.open_resource(id)
    return "Saved"
