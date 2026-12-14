"""Maps domain exceptions onto the status codes the clients rely on.

The bodies keep the shape the Flask app returned: a bare JSON string for most
errors, a structured payload for a volume that is not ready yet, and connexion's
problem document for the errors connexion raised itself (a missing token, a
request that does not match the contract).
"""

import json

from django.http import HttpResponse
from ninja.errors import AuthenticationError, ValidationError

from cloudharness import log as logger

from workspaces.exceptions import (
    BadRequest,
    Conflict,
    Forbidden,
    Http401,
    Http403,
    NotAllowed,
    NotAuthorized,
    NotFoundError,
    PageNotFound,
    ResourceNotAvailable,
    VolumeNotReady,
)


def problem(title, detail, status):
    """A problem document, as connexion answered for errors it raised itself."""
    return HttpResponse(
        json.dumps({"type": "about:blank", "title": title, "detail": detail, "status": status}),
        status=status,
        content_type="application/problem+json",
    )


def _describe(errors) -> str:
    """One line per invalid field, e.g. ``body.name: Field required``."""
    lines = []
    for error in errors or []:
        location = ".".join(str(part) for part in error.get("loc", ()) if part != "payload")
        lines.append(f"{location}: {error.get('msg', 'invalid')}" if location else error.get("msg", ""))
    return "; ".join(lines) or "Invalid request"


def add_exception_handlers(api):
    @api.exception_handler(ValidationError)
    def invalid_request(request, exc):
        # connexion validated requests against the contract and answered 400;
        # ninja's default is 422, which the clients do not expect.
        return problem("Bad Request", _describe(exc.errors), 400)

    @api.exception_handler(AuthenticationError)
    def missing_token(request, exc):
        return problem("Unauthorized", "No authorization token provided", 401)

    @api.exception_handler(Http401)
    def unauthorized(request, exc):
        return api.create_response(request, {"message": "Unauthorized"}, status=401)

    @api.exception_handler(Http403)
    def forbidden(request, exc):
        return api.create_response(request, {"message": "Forbidden"}, status=403)

    @api.exception_handler(NotAuthorized)
    def not_authorized(request, exc):
        return api.create_response(
            request,
            str(exc) or "Access to the requested resources not authorized",
            status=401,
        )

    @api.exception_handler(PageNotFound)
    def page_not_found(request, exc):
        # flask-sqlalchemy aborted with werkzeug's generic 404.
        return problem(
            "Not Found",
            "The requested URL was not found on the server. If you entered the URL "
            "manually please check your spelling and try again.",
            404,
        )

    @api.exception_handler(NotFoundError)
    def not_found(request, exc):
        return api.create_response(request, str(exc) or "Not found", status=404)

    @api.exception_handler(NotAllowed)
    def not_allowed(request, exc):
        # The portal shows its "quota exceeded" dialog on a 405.
        return api.create_response(request, str(exc) or "Not allowed", status=405)

    @api.exception_handler(BadRequest)
    def bad_request(request, exc):
        return api.create_response(request, str(exc) or "Bad request", status=400)

    @api.exception_handler(Forbidden)
    def forbidden_operation(request, exc):
        return api.create_response(request, str(exc) or "Forbidden", status=403)

    @api.exception_handler(Conflict)
    def conflict(request, exc):
        return api.create_response(request, str(exc) or "Conflict", status=409)

    @api.exception_handler(ResourceNotAvailable)
    def resource_not_available(request, exc):
        return api.create_response(request, str(exc), status=422)

    @api.exception_handler(VolumeNotReady)
    def volume_not_ready(request, exc):
        # The portal retries on this specific payload.
        return api.create_response(
            request,
            {"error": "volume_not_ready", "message": str(exc)},
            status=503,
        )

    from workspaces.services.dandi.uploads import DandiFailed, DandiUnavailable

    @api.exception_handler(DandiUnavailable)
    def dandi_unavailable(request, exc):
        return api.create_response(request, "DANDI uploads are not available right now", status=503)

    @api.exception_handler(DandiFailed)
    def dandi_failed(request, exc):
        return api.create_response(request, str(exc), status=502)

    @api.exception_handler(Exception)
    def internal_error(request, exc):
        logger.exception("Unhandled error serving %s", request.path)
        return api.create_response(request, "Internal server error", status=500)
