"""``POST /dandi/get_upload_urls`` and ``POST /dandi/validate_upload``.

1. get_upload_urls: reserve the upload, return the S3 part URLs.
2. The client PUTs each part to S3 itself; the bytes never pass through OSB.
3. validate_upload: complete, validate and register the asset, in one call so a
   half-finished upload never leaves an asset pointing at an unvalidated blob.

OSB builds the asset path from the caller's id, so no caller can write over
another's files.
"""

import uuid

from cloudharness import log as logger

from workspaces.exceptions import BadRequest, Forbidden
from workspaces.schema import (
    DandiUploadPart,
    DandiUploadUrlsRequest,
    DandiUploadUrlsResponse,
    DandiValidateUploadRequest,
    DandiValidateUploadResponse,
)
from workspaces.services.dandi import client, credentials
from workspaces.services.dandi.filenames import secure_filename


class DandiUnavailable(Exception):
    """503: uploads cannot be served right now (no key for that user, or no Keycloak)."""


class DandiFailed(Exception):
    """502: the DANDI deployment refused or failed a call."""


def asset_path(sub: str, filename: str) -> str:
    """Built here, never taken from the request, so a caller can't write over another's files.

    ``secure_filename`` strips ``../``, ``/`` and characters DANDI rejects, such as ``@``.
    """
    return f"{sub}/{uuid.uuid4()}/{secure_filename(filename) or 'unnamed'}"


def assert_path_owned_by_caller(path: str, sub: str) -> None:
    """validate_upload echoes back the path get_upload_urls returned: it must still be the caller's."""
    segments = (path or "").split("/")
    if len(segments) != 3 or segments[0] != sub:
        logger.warning("DANDI upload refused: the path %r does not belong to the caller", path)
        raise Forbidden(f"The path does not belong to the caller: {path!r}")


def assert_all_parts(parts: list) -> None:
    """A missing part would complete a truncated file, which only fails later, less clearly."""
    numbers = sorted(p["part_number"] for p in parts)
    if numbers != list(range(1, len(numbers) + 1)):
        raise BadRequest(f"parts must be numbered 1..{len(numbers)} with none missing; got {numbers}")


def _api_key(username):
    try:
        return credentials.dandi_api_key(username)
    except credentials.DandiKeyMissing as exc:
        # Ours to fix, not the caller's: details go to the log (and Sentry) only.
        logger.error("DANDI upload misconfigured: %s", exc)
        raise DandiUnavailable() from exc
    except credentials.DandiKeyUnavailable as exc:
        logger.error("DANDI upload unavailable: %s", exc)
        raise DandiUnavailable() from exc


def _dandi(call, *args):
    try:
        return call(*args)
    except client.DandiError as exc:
        logger.error("DANDI call failed: %s", exc)
        raise DandiFailed(str(exc)) from exc


def get_upload_urls(request: DandiUploadUrlsRequest, sub: str) -> DandiUploadUrlsResponse:
    api_url = client.DANDI_API_URLS[request.instance.value]
    path = asset_path(sub, request.filename)
    init = _dandi(
        client.initialize_upload,
        api_url,
        _api_key(request.username),
        request.dandiset_id,
        request.size,
        request.dandi_etag,
    )
    # When the deployment already has the content: no upload_id or parts, just its blob_id.
    return DandiUploadUrlsResponse(
        dandiset_id=request.dandiset_id,
        upload_id=init.get("upload_id"),
        path=path,
        parts=[DandiUploadPart(part_number=p["part_number"], url=p["upload_url"]) for p in init["parts"]],
        blob_id=init.get("blob_id"),
    )


def validate_upload(request: DandiValidateUploadRequest, sub: str) -> DandiValidateUploadResponse:
    api_url = client.DANDI_API_URLS[request.instance.value]
    assert_path_owned_by_caller(request.path, sub)
    api_key = _api_key(request.username)

    if request.blob_id:
        # The deployment already had the content: nothing to complete or validate.
        blob_id = request.blob_id
    else:
        if not request.upload_id or not request.parts:
            raise BadRequest("upload_id and parts are required when blob_id is not set")
        parts = [{"part_number": p.part_number, "size": p.size, "etag": p.etag} for p in request.parts]
        assert_all_parts(parts)
        _dandi(client.complete_upload, api_url, api_key, request.upload_id, parts)
        blob_id = _dandi(client.validate_upload, api_url, api_key, request.upload_id)["blob_id"]

    asset = _dandi(client.register_asset, api_url, api_key, request.dandiset_id, request.path, blob_id)
    return DandiValidateUploadResponse(
        asset_id=asset["asset_id"],
        asset_path=asset["path"],
        dandiset_id=request.dandiset_id,
        download_url=client.asset_download_url(api_url, asset["asset_id"]),
    )
