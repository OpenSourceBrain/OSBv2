from typing import Optional

from ninja import Router

from workspaces.api.docs import doc_responses, no_content
from workspaces.api.security import bearer_auth
from workspaces.schema import InlineResponse2003, Tag
from workspaces.services import tag_service

router = Router()

NOT_FOUND = {404: "The tag was not found."}


@router.get("", response=InlineResponse2003, summary="Used to list all available tags.")
def tag_get(request, page: int = 1, per_page: int = 20, q: Optional[str] = None):
    return tag_service.search(request, page=page, per_page=per_page, q=q)


@router.post(
    "",
    response={201: Tag},
    auth=bearer_auth,
    openapi_extra=doc_responses({400: "The Tag already exists."}),
    summary=(
        "Used to save a Tag to the repository. The user_id (keycloak user id) will "
        "be automatically filled with the current user"
    ),
)
def tag_post(request, payload: Tag):
    return 201, tag_service.create(request, payload)


@router.get(
    "/{id}",
    response=Tag,
    openapi_extra=doc_responses(NOT_FOUND),
    summary="Used to retrieve an tag from the repository.",
)
def tag_id_get(request, id: int):
    return tag_service.get(request, id)


@router.put(
    "/{id}",
    response=Tag,
    auth=bearer_auth,
    openapi_extra=doc_responses(NOT_FOUND),
    summary="Update an tag in the repository.",
)
def tag_id_put(request, id: int, payload: Tag):
    return tag_service.update(request, id, payload)


@router.delete(
    "/{id}",
    response={204: None},
    auth=bearer_auth,
    openapi_extra=doc_responses(NOT_FOUND),
    summary="Delete an tag from the repository.",
)
def tag_id_delete(request, id: int):
    tag_service.delete(request, id)
    return no_content()
