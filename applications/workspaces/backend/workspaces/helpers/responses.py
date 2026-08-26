"""Maps domain exceptions onto the status codes the clients rely on.

The bodies keep the shape the Flask app returned: a bare JSON string for most
errors, and a structured payload for a volume that is not ready yet.
"""

from cloudharness import log as logger

from workspaces.exceptions import (
    BadRequest,
    Http401,
    Http403,
    NotAllowed,
    NotAuthorized,
    NotFoundError,
    ResourceNotAvailable,
    VolumeNotReady,
)


def add_exception_handlers(api):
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

    @api.exception_handler(Exception)
    def internal_error(request, exc):
        logger.exception("Unhandled error serving %s", request.path)
        return api.create_response(request, "Internal server error", status=500)
