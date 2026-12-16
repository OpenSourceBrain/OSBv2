"""``/dandi``: uploads into a DANDI deployment, implemented by the DANDI adapter (``uploads``)."""

from ninja import Router

from workspaces.api import credentials
from workspaces.api.docs import doc_responses
from workspaces.api.security import bearer_auth
from workspaces.schema import (
    DandiUploadUrlsRequest,
    DandiUploadUrlsResponse,
    DandiValidateUploadRequest,
    DandiValidateUploadResponse,
)
from workspaces.services.osbrepository_adapters.dandi import uploads

router = Router(tags=["dandi"])

ERRORS = {
    400: (
        "A missing or invalid field, or an unknown instance; or no username while the "
        "caller's client may use several stored credentials."
    ),
    401: "Missing or invalid OSB token.",
    403: (
        "Without a dandi-api-key cookie, no stored credentials of that username are lent to "
        "the token's client, or the instance is not the one their key belongs to; with one, "
        "DANDI refused that key; or the path does not belong to the caller."
    ),
    502: "The DANDI deployment refused or failed the call.",
    503: (
        "The stored credentials are not available (their key or instance is not configured, "
        "or DANDI refused the key)."
    ),
}

OWN_KEY_COOKIE = credentials.cookie_parameter(
    credentials.DANDI_KEY_COOKIE,
    "The caller's own DANDI API key, to sign the upload with instead of stored credentials.",
)


def _uploader(request, payload):
    """The caller, with its own DANDI key as auth_token if it sent one, else the stored credentials it names."""
    return uploads.authorized_uploader(
        payload.username, credentials.caller_credential(request, credentials.DANDI_KEY_COOKIE)
    )


def _docs():
    return {**doc_responses(ERRORS), "parameters": [OWN_KEY_COOKIE]}


@router.post(
    "/get_upload_urls",
    response={200: DandiUploadUrlsResponse},
    auth=bearer_auth,
    openapi_extra=_docs(),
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
    return uploads.get_upload_urls(payload, _uploader(request, payload))


@router.post(
    "/validate_upload",
    response={201: DandiValidateUploadResponse},
    auth=bearer_auth,
    openapi_extra=_docs(),
    summary=(
        "Complete the multipart upload, validate the blob and register the asset in the "
        "dandiset's draft."
    ),
)
def validate_upload(request, payload: DandiValidateUploadRequest):
    return 201, uploads.validate_upload(payload, _uploader(request, payload))
