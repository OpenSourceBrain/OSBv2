"""Uploads into a DANDI deployment, signed by OSB with the caller's key or with stored credentials.

``POST /dandi/get_upload_urls`` and ``POST /dandi/validate_upload``:

1. get_upload_urls: reserve the upload, return the S3 part URLs.
2. The client PUTs each part to S3 itself; the bytes never pass through OSB.
3. validate_upload: complete, validate and register the asset, in one call so a
   half-finished upload never leaves an asset pointing at an unvalidated blob.

Every upload needs a verified Keycloak token, and is signed with one of two kinds of key:

- **The caller's own**, the ``auth_token`` the API controller passes (the ``dandi-api-key`` cookie, see
  ``workspaces/api/credentials.py``): the upload is the caller's, with its rights at DANDI, so any signed-in
  caller may make it, to any DANDI deployment. If DANDI refuses the key, the caller gets a 403.
- **Otherwise stored credentials**, chosen by the request's ``username`` among those the deployment holds,
  ``adapters.dandi.uploads.credentials`` in the workspaces values.yaml. Each is lent only to the Keycloak
  clients it lists (by the token's ``azp``), and only for uploads to the DANDI deployment it belongs to. Its
  key is the workspaces secret ``dandi-api-key-<name>``, set by the pipeline. A name that isn't configured, or
  isn't lent to the caller's client, gets a 403 before any key is read; a caller whose client may use exactly
  one may leave ``username`` out. If the key or its instance is missing, or DANDI refuses the key, the caller
  gets a 503 and the error log says why.

OSB builds the asset path from the caller's id, so no caller can write over
another's files.
"""

import re
import uuid
from functools import partial
from typing import NamedTuple, Optional

from cloudharness import log as logger

from workspaces.exceptions import BadRequest, Forbidden, ServiceUnavailable, UpstreamError
from workspaces.schema import (
    DandiUploadPart,
    DandiUploadUrlsRequest,
    DandiUploadUrlsResponse,
    DandiValidateUploadRequest,
    DandiValidateUploadResponse,
)
from workspaces.services import auth

from ..adapter_secrets import APP_NAME, AdapterSecret, AdapterSecretError
from ..utils import adapter_config
from . import client
from .filenames import secure_filename



# Credential names: they become secret names (dandi-api-key-<name>) and Codefresh variables, so lowercase letters,
# digits and hyphens only.
NAME_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


class Credential(NamedTuple):
    """Stored DANDI credentials: ``adapters.dandi.uploads.credentials.<name>``."""

    name: str
    #: The Keycloak clients (a token's ``azp``) whose users may sign with it.
    clients: frozenset
    #: The DANDI deployment (a DANDI_API_URLS name) the key belongs to: it is only ever sent there.
    instance: str


def credentials() -> dict:
    """The stored credentials the deployment holds, by name; those with an invalid name are left out."""
    configured = (adapter_config("dandi").get("uploads") or {}).get("credentials") or {}
    found = {}
    for name, settings in configured.items():
        if not isinstance(name, str) or not NAME_RE.fullmatch(name):
            logger.error("adapters.dandi.uploads.credentials: %r is not a valid name (a-z, 0-9 and -)", name)
            continue
        settings = settings or {}
        found[name] = Credential(name, frozenset(settings.get("clients") or ()), settings.get("instance") or "")
    return found


def _instance(credential: Credential) -> str:
    if credential.instance not in client.DANDI_API_URLS:
        raise AdapterSecretError(
            f"adapters.dandi.uploads.credentials.{credential.name}.instance is {credential.instance!r}, "
            f"not one of {', '.join(client.DANDI_API_URLS)}"
        )
    return credential.instance


def _key_accepted(credential: Credential, api_key: str) -> str:
    """For `manage.py adapter_secrets check`: whether the deployment the key belongs to accepts it."""
    instance = _instance(credential)
    accepted = client.key_accepted(client.DANDI_API_URLS[instance], api_key)
    if accepted is None:
        raise AdapterSecretError(f"{instance} could not be asked")
    if not accepted:
        raise AdapterSecretError(
            f"{instance} does not accept it: was it ever set? (CloudHarness writes random characters into a "
            "secret that was never set)"
        )
    return f"accepted by {instance}"


def api_key(credential: Credential) -> AdapterSecret:
    """The secret holding the credentials' key: ``dandi-api-key-<name>``."""
    return AdapterSecret(
        "dandi",
        f"api-key-{credential.name}",
        f"the DANDI API key of the stored credentials {credential.name}",
        verify=partial(_key_accepted, credential),
    )


def api_keys() -> list:
    """Every stored credentials' key, for the DANDI adapter's ``secrets``."""
    return [api_key(credential) for credential in credentials().values()]


class DandiUnavailable(ServiceUnavailable):
    """503: uploads cannot be served right now (no usable key)."""


class DandiFailed(UpstreamError):
    """502: the DANDI deployment refused or failed a call."""


class Uploader(NamedTuple):
    sub: str
    #: The caller's own key, or None to sign with ``credential``'s.
    auth_token: Optional[str]
    credential: Optional[Credential]


def authorized_uploader(username: Optional[str] = None, auth_token: Optional[str] = None) -> Uploader:
    """The caller, and whose key its upload is signed with: ``auth_token``, the caller's own, if the controller
    passes one; else the stored credentials ``username`` names, if they are lent to the caller's client.

    ``username`` is only ever looked up among the configured names: nothing is read for a name that isn't
    there. Only a verified token says who the caller is and which client the token was issued to: a caller
    recognised through the gatekeeper's cookie alone (``request.user``) is refused.
    """
    claims = auth.keycloak_token_claims() or {}
    sub = claims.get("sub")
    if sub and auth_token:
        return Uploader(sub, auth_token, None)
    client_id = claims.get("azp")
    available = {name: c for name, c in credentials().items() if client_id in c.clients} if sub else {}
    if username:
        credential = available.get(username)
    elif len(available) > 1:
        raise BadRequest(f"username must name the DANDI credentials to use: tokens issued to {client_id!r} may use several")
    else:
        credential = next(iter(available.values()), None)
    if credential is None:
        logger.warning("DANDI upload refused: credentials %r for a token issued to %r", username, client_id)
        named = f" named {username!r}" if username else ""
        raise Forbidden(f"No DANDI credentials{named} are available to tokens issued to {client_id!r}")
    return Uploader(sub, None, credential)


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


def _api_key(uploader: Uploader, instance: str) -> str:
    if uploader.auth_token:
        return uploader.auth_token
    credential = uploader.credential
    try:
        if instance != _instance(credential):
            raise Forbidden(f"The DANDI credentials {credential.name!r} are only for uploads to {credential.instance}")
        return api_key(credential).value()
    except AdapterSecretError as exc:
        # Ours to fix, not the caller's: details go to the log (and Sentry) only.
        logger.error("DANDI uploads unavailable: %s", exc)
        raise DandiUnavailable("DANDI uploads are not available right now") from exc


def _dandi(uploader: Uploader, call, *args):
    try:
        return call(*args)
    except client.DandiKeyRejected as exc:
        if uploader.auth_token:
            raise Forbidden("DANDI refused the key sent in the dandi-api-key cookie") from exc
        secret = api_key(uploader.credential).secret_name
        logger.error("DANDI uploads unavailable: DANDI refused the %s secret %s: %s", APP_NAME, secret, exc)
        raise DandiUnavailable("DANDI uploads are not available right now") from exc
    except client.DandiError as exc:
        logger.error("DANDI call failed: %s", exc)
        raise DandiFailed(str(exc)) from exc


def get_upload_urls(request: DandiUploadUrlsRequest, uploader: Uploader) -> DandiUploadUrlsResponse:
    api_url = client.DANDI_API_URLS[request.instance.value]
    path = asset_path(uploader.sub, request.filename)
    init = _dandi(
        uploader,
        client.initialize_upload,
        api_url,
        _api_key(uploader, request.instance.value),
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


def validate_upload(request: DandiValidateUploadRequest, uploader: Uploader) -> DandiValidateUploadResponse:
    api_url = client.DANDI_API_URLS[request.instance.value]
    assert_path_owned_by_caller(request.path, uploader.sub)
    api_key = _api_key(uploader, request.instance.value)

    if request.blob_id:
        # The deployment already had the content: nothing to complete or validate.
        blob_id = request.blob_id
    else:
        if not request.upload_id or not request.parts:
            raise BadRequest("upload_id and parts are required when blob_id is not set")
        parts = [{"part_number": p.part_number, "size": p.size, "etag": p.etag} for p in request.parts]
        assert_all_parts(parts)
        _dandi(uploader, client.complete_upload, api_url, api_key, request.upload_id, parts)
        blob_id = _dandi(uploader, client.validate_upload, api_url, api_key, request.upload_id)["blob_id"]

    asset = _dandi(uploader, client.register_asset, api_url, api_key, request.dandiset_id, request.path, blob_id)
    return DandiValidateUploadResponse(
        asset_id=asset["asset_id"],
        asset_path=asset["path"],
        dandiset_id=request.dandiset_id,
        download_url=client.asset_download_url(api_url, asset["asset_id"]),
    )
