"""Upload calls to a DANDI deployment. Every call is given the deployment's API URL, the key and the
dandiset; this module holds no credentials (uploads.py reads the key). adapter.py only reads from the
public archive.
"""
import mimetypes

import requests

# The DANDI deployments an upload can go to, as dandi-cli names them (LINC left out: private, unverified):
# https://github.com/dandi/dandi-cli/blob/0.81.0/dandi/consts.py#L134
DANDI_API_URLS = {
    "dandi": "https://api.dandiarchive.org/api",
    "dandi-sandbox": "https://api.sandbox.dandiarchive.org/api",
    "ember-dandi": "https://api-dandi.emberarchive.org/api",
    "ember-dandi-sandbox": "https://api-dandi.sandbox.emberarchive.org/api",
}

# The digest key DANDI stores and echoes back in asset metadata.
_DANDI_ETAG_ALGORITHM = "dandi:dandi-etag"


class DandiError(RuntimeError):
    """A DANDI or S3 call failed. The message carries the response body, never a key."""


class DandiKeyRejected(DandiError):
    """DANDI answered 401 to a signed call: the key is not one of that deployment's (or was never set)."""


# (connect, read) seconds. Without one, a call DANDI or S3 never answers holds a server worker forever.
DANDI_REQUEST_TIMEOUT = (15, 90)


def _headers(api_key: str) -> dict:
    return {"Authorization": f"token {api_key}"}


def _check(resp, what: str, signed: bool = True):
    """Keeps DANDI's explanation of a failure, which raise_for_status() drops (never the request)."""
    if signed and resp.status_code == 401:
        raise DandiKeyRejected(f"DANDI {what} refused the key: HTTP 401: {resp.text[:200]}")
    if not resp.ok:
        raise DandiError(f"DANDI {what} failed: HTTP {resp.status_code}: {resp.text[:1000]}")
    return resp


def get_blob_by_digest(api_url: str, api_key: str, dandi_etag: str) -> dict | None:
    """POST /blobs/digest/: returns the existing AssetBlob for this content, or None.

    DANDI separates blobs (content-addressed, deduplicated archive-wide) from assets (a path
    + metadata pointing at a blob), so identical content uploaded twice is one blob with two
    assets. This is how we resolve the blob when initialize_upload reports it already exists.
    """
    resp = requests.post(
        f"{api_url}/blobs/digest/",
        timeout=DANDI_REQUEST_TIMEOUT,
        headers=_headers(api_key),
        json={"algorithm": _DANDI_ETAG_ALGORITHM, "value": dandi_etag},
    )
    if resp.status_code == 404:
        return None
    _check(resp, "get_blob_by_digest")
    return resp.json()


def initialize_upload(api_url: str, api_key: str, dandiset_id: str, size: int, dandi_etag: str) -> dict:
    """POST /uploads/initialize/: returns {upload_id, parts: [{part_number, size, upload_url}]}.

    Reserves space for content only; the asset path is supplied later, at `register_asset`.
    `dandi_etag` must already be in DANDI's S3-multipart format (`<32-hex>-<part count>`),
    computed client-side since bytes never reach here.

    A 409 here is not a failure: it means this exact content is already in the archive, so there
    is nothing to transfer. We resolve the existing blob and return `{"blob_id": ...}` with no
    parts, letting the caller skip straight to registering a new asset against it.
    """
    resp = requests.post(
        f"{api_url}/uploads/initialize/",
        timeout=DANDI_REQUEST_TIMEOUT,
        headers=_headers(api_key),
        json={
            "contentSize": size,
            "dandiset": dandiset_id,
            "digest": {"algorithm": _DANDI_ETAG_ALGORITHM, "value": dandi_etag},
        },
    )
    if resp.status_code == 409:
        blob = get_blob_by_digest(api_url, api_key, dandi_etag)
        if not blob:
            raise DandiError(
                f"DANDI reported the blob already exists (409) but no blob matches digest {dandi_etag}"
            )
        return {"upload_id": None, "parts": [], "blob_id": blob["blob_id"]}

    _check(resp, "initialize_upload")
    return resp.json()


def complete_upload(api_url: str, api_key: str, upload_id: str, parts: list) -> dict:
    """POST /uploads/{upload_id}/complete/, then POST the returned presigned S3
    CompleteMultipartUpload request ourselves; the client never sees this request.

    `parts` is [{part_number, size, etag}], `etag` being what S3 returned for each part PUT.
    """
    resp = requests.post(
        f"{api_url}/uploads/{upload_id}/complete/",
        timeout=DANDI_REQUEST_TIMEOUT,
        headers=_headers(api_key),
        json={"parts": parts},
    )
    _check(resp, "complete_upload")
    completion = resp.json()

    s3_resp = requests.post(
        completion["complete_url"],
        timeout=DANDI_REQUEST_TIMEOUT,
        data=completion["body"],
        headers={"Content-Type": "text/xml"},
    )
    _check(s3_resp, "S3 complete-multipart", signed=False)
    return {"status": s3_resp.status_code}


def validate_upload(api_url: str, api_key: str, upload_id: str) -> dict:
    """POST /uploads/{upload_id}/validate/: returns AssetBlob: {blob_id, etag, size, sha256}."""
    resp = requests.post(f"{api_url}/uploads/{upload_id}/validate/", headers=_headers(api_key), timeout=DANDI_REQUEST_TIMEOUT)
    _check(resp, "validate_upload")
    return resp.json()


def register_asset(api_url: str, api_key: str, dandiset_id: str, path: str, blob_id: str) -> dict:
    """POST the completed blob into the dandiset's draft version as a new asset.

    The collection endpoint takes POST (PUT updates one asset, at `.../assets/{asset_id}/`).
    `path` goes inside `metadata`, not at the top level.

    `schemaKey` and `encodingFormat` are the only fields the dandi-schema `Asset` model requires
    beyond those DANDI fills in itself (contentSize, digest, id, contentUrl); without them every
    asset fails validation with "'X' is a required property". Subject and session metadata are not
    set here.
    """
    encoding_format, _ = mimetypes.guess_type(path)
    resp = requests.post(
        f"{api_url}/dandisets/{dandiset_id}/versions/draft/assets/",
        timeout=DANDI_REQUEST_TIMEOUT,
        headers=_headers(api_key),
        json={
            "metadata": {
                "path": path,
                "schemaKey": "Asset",
                "encodingFormat": encoding_format or "application/octet-stream",
            },
            "blob_id": blob_id,
        },
    )
    if resp.status_code == 409:
        # Already registered at this path: almost always a retry after something later failed.
        # Reuse it rather than failing, so validate_upload is idempotent.
        existing = get_asset_by_path(api_url, api_key, dandiset_id, path)
        if existing:
            return existing
    _check(resp, f"register_asset(path={path!r})")
    return resp.json()


def get_asset_by_path(api_url: str, api_key: str, dandiset_id: str, path: str) -> dict | None:
    """GET the asset at an exact path in the draft version, or None."""
    resp = requests.get(
        f"{api_url}/dandisets/{dandiset_id}/versions/draft/assets/",
        timeout=DANDI_REQUEST_TIMEOUT,
        headers=_headers(api_key),
        params={"path": path},
    )
    _check(resp, f"get_asset_by_path(path={path!r})")
    for asset in resp.json().get("results", []):
        if asset.get("path") == path:
            return asset
    return None


def asset_download_url(api_url: str, asset_id: str) -> str:
    """The asset's download endpoint (redirects to S3). Needs a key while the dandiset is embargoed."""
    return f"{api_url}/assets/{asset_id}/download/"


def key_accepted(api_url: str, api_key: str) -> bool | None:
    """Whether the deployment accepts the key, or None if it could not be asked.

    GET /auth/token/ answers 200 to a valid key and 401 to any other: dandi-cli checks a key the same way.
    """
    try:
        resp = requests.get(f"{api_url}/auth/token/", headers=_headers(api_key), timeout=DANDI_REQUEST_TIMEOUT)
    except requests.RequestException:
        return None
    if resp.ok:
        return True
    return False if resp.status_code in (401, 403) else None
