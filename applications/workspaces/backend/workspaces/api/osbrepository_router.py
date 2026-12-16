from typing import Optional

from ninja import File, Router, UploadedFile

from workspaces.api import credentials
from workspaces.api.docs import doc_responses, no_content
from workspaces.api.security import bearer_auth
from workspaces.exceptions import NotAuthorized, NotFoundError
from workspaces.schema import (
    InlineResponse2001,
    OSBRepository,
    RepositoryInfo,
    RepositoryType,
)
from workspaces.services import osbrepository_adapters, osbrepository_service
from workspaces.services.auth import keycloak_user_id
from workspaces.utils.images import REPOSITORY_DIR, save_image

router = Router()

NOT_FOUND = {404: "The repository was not found."}

# Reading a repository from its provider (credentials.repository_auth_token).
READ_DOCS = {
    **doc_responses(NOT_FOUND),
    "parameters": [
        credentials.cookie_parameter(
            credentials.GITHUB_TOKEN_COOKIE,
            "The caller's own GitHub token, to read a GitHub repository with instead of the deployment's.",
        )
    ],
}


@router.get(
    "", response=InlineResponse2001, summary="Used to list all available repositories."
)
def osbrepository_get(
    request,
    page: int = 1,
    per_page: int = 20,
    q: Optional[str] = None,
    tags: Optional[str] = None,
    types: Optional[str] = None,
    user_id: Optional[str] = None,
):
    return osbrepository_service.search(
        request,
        page=page,
        per_page=per_page,
        q=q,
        tags=tags,
        types=types,
        user_id=user_id,
    )


@router.post(
    "",
    response={201: OSBRepository},
    auth=bearer_auth,
    openapi_extra=doc_responses({400: "The OSB repository already exists."}),
    summary=(
        "Used to save a OSB Repository. The user_id (keycloak user id) will be "
        "automatically filled with the current user"
    ),
)
def osbrepository_post(request, payload: OSBRepository):
    return 201, osbrepository_service.create(request, payload)


@router.get(
    "/description",
    response=str,
    openapi_extra=READ_DOCS,
    summary="Used to retrieve description for a repository.",
)
def get_description(request, uri: str, repository_type: RepositoryType, context: str):
    adapter = osbrepository_adapters.get_repository_adapter(
        repository_type=repository_type,
        uri=uri,
        auth_token=credentials.repository_auth_token(request, repository_type),
    )
    if adapter is None:
        raise NotFoundError("The repository was not found.")
    # The requested context is honoured; the Flask app ignored it and always
    # described the first context.
    if not context:
        contexts = adapter.get_contexts()
        context = contexts[0] if contexts else None
    return adapter.get_description(context)


@router.get(
    "/info",
    response=RepositoryInfo,
    openapi_extra=READ_DOCS,
    summary="Used to retrieve a list of contexts of a repository.",
)
def get_info(request, uri: str, repository_type: RepositoryType):
    adapter = osbrepository_adapters.get_repository_adapter(
        repository_type=repository_type,
        uri=uri,
        auth_token=credentials.repository_auth_token(request, repository_type),
    )
    if adapter is None:
        raise NotFoundError("The repository was not found.")
    return adapter.get_info()


@router.get(
    "/{id}",
    response=OSBRepository,
    openapi_extra=READ_DOCS,
    summary="Used to retrieve a repository.",
)
def osbrepository_id_get(request, id: int, context: Optional[str] = None):
    auth_token = credentials.repository_auth_token(request, osbrepository_service.repository_type(id))
    return osbrepository_service.get(request, id, context=context, auth_token=auth_token)


@router.put(
    "/{id}",
    response=OSBRepository,
    auth=bearer_auth,
    openapi_extra=doc_responses({404: "The workspace was not found."}),
    summary="Update a OSB repository.",
)
def osbrepository_id_put(
    request, id: int, payload: OSBRepository, context: Optional[str] = None
):
    # `context` is part of the path's shared parameters in the published
    # contract, so the generated clients pass it; it does not affect the update.
    return osbrepository_service.update(request, id, payload)


@router.delete(
    "/{id}",
    response={204: None},
    auth=bearer_auth,
    openapi_extra=doc_responses({404: "The OSBRepository was not found."}),
    summary="Delete a OSBRepository.",
)
def osbrepository_id_delete(request, id: int, context: Optional[str] = None):
    osbrepository_service.delete(request, id)
    return no_content()


@router.post(
    "/{id}/thumbnail/",
    response=str,
    auth=bearer_auth,
    openapi_extra=doc_responses(
        {404: "The repository was not found or the thumbnail was not specified"}
    ),
    operation_id="workspaces.controllers.osbrepository_controller.setthumbnail",
    summary="Sets the thumbnail of the workspace.",
)
def osbrepository_setthumbnail(
    request, id: int, thumbNail: UploadedFile = File(None)
):
    repository = osbrepository_service.get_entity(id)
    if repository is None:
        raise NotFoundError(f"Repository with id {id} not found.")
    if not thumbNail:
        raise NotFoundError("Thumbnail is not specified.")
    if not osbrepository_service.can_write(repository, keycloak_user_id(request)):
        raise NotAuthorized("Access to the requested resources not authorized")

    repository.thumbnail = save_image(
        id, thumbNail, dirname=REPOSITORY_DIR, filename_base="thumbnail"
    )
    repository.save(update_fields=["thumbnail"])
    return "Saved"
