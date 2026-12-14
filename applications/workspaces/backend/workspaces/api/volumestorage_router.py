from typing import Optional

from ninja import Router

from workspaces.api.docs import doc_responses, no_content
from workspaces.api.security import bearer_auth
from workspaces.schema import InlineResponse2002, VolumeStorage
from workspaces.services import volume_storage_service

router = Router()

NOT_FOUND = {404: "The volumestorage was not found."}


@router.get(
    "",
    response=InlineResponse2002,
    auth=bearer_auth,
    summary="Used to list all available volumestorages.",
)
def volumestorage_get(
    request, page: int = 1, per_page: int = 20, q: Optional[str] = None
):
    return volume_storage_service.search(request, page=page, per_page=per_page, q=q)


@router.post(
    "",
    response={201: VolumeStorage},
    auth=bearer_auth,
    openapi_extra=doc_responses({400: "The VolumeStorage already exists."}),
    summary=(
        "Used to save a VolumeStorage to the repository. The user_id (keycloak user "
        "id) will be automatically filled with the current user"
    ),
)
def volumestorage_post(request, payload: VolumeStorage):
    return 201, volume_storage_service.create(request, payload)


@router.get(
    "/{id}",
    response=VolumeStorage,
    openapi_extra=doc_responses(NOT_FOUND),
    summary="Used to retrieve an volumestorage from the repository.",
)
def volumestorage_id_get(request, id: int):
    return volume_storage_service.get(request, id)


@router.put(
    "/{id}",
    response=VolumeStorage,
    auth=bearer_auth,
    openapi_extra=doc_responses(NOT_FOUND),
    summary="Update an volumestorage in the repository.",
)
def volumestorage_id_put(request, id: int, payload: VolumeStorage):
    return volume_storage_service.update(request, id, payload)


@router.delete(
    "/{id}",
    response={204: None},
    auth=bearer_auth,
    openapi_extra=doc_responses(NOT_FOUND),
    summary="Delete an volumestorage from the repository.",
)
def volumestorage_id_delete(request, id: int):
    volume_storage_service.delete(request, id)
    return no_content()
