from ninja import Router

from workspaces.api.docs import doc_responses
from workspaces.api.security import bearer_auth
from workspaces.exceptions import NotAuthorized
from workspaces.schema import (
    DandiUploadUrlsRequest,
    DandiUploadUrlsResponse,
    DandiValidateUploadRequest,
    DandiValidateUploadResponse,
)
from workspaces.services.auth import keycloak_user_id
from workspaces.services.dandi import uploads

router = Router(tags=["dandi"])

ERRORS = {
    400: "A missing or invalid field, or an unknown instance.",
    401: "Missing or invalid OSB token.",
    403: "The path does not belong to the caller.",
    502: "The DANDI deployment refused or failed the call.",
    503: "Uploads are not available (no key for that user, or Keycloak unreachable).",
}


def _caller(request) -> str:
    sub = keycloak_user_id(request)
    if not sub:
        raise NotAuthorized("Not authorized")
    return sub


@router.post(
    "/get_upload_urls",
    response={200: DandiUploadUrlsResponse},
    auth=bearer_auth,
    openapi_extra=doc_responses(ERRORS),
    summary=(
        "Reserve an upload into a dandiset and return presigned part URLs. OSB builds "
        "the asset path from the caller's id."
    ),
    description=(
        "Upload reserved: presigned S3 part URLs the client PUTs to directly, or, when "
        "the deployment already holds this content, no parts and the existing blob_id."
    ),
)
def get_upload_urls(request, payload: DandiUploadUrlsRequest):
    return uploads.get_upload_urls(payload, _caller(request))


@router.post(
    "/validate_upload",
    response={201: DandiValidateUploadResponse},
    auth=bearer_auth,
    openapi_extra=doc_responses(ERRORS),
    summary=(
        "Complete the multipart upload, validate the blob and register the asset in the "
        "dandiset's draft."
    ),
)
def validate_upload(request, payload: DandiValidateUploadRequest):
    return 201, uploads.validate_upload(payload, _caller(request))
