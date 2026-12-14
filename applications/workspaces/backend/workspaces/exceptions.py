class Http401(Exception):
    pass


class Http403(Exception):
    pass


class NotAuthorized(Exception):
    """The caller may not access this object -> 401."""


class NotFoundError(Exception):
    """The object does not exist -> 404."""


class PageNotFound(NotFoundError):
    """A page outside the result set -> 404, worded as werkzeug's."""


class NotAllowed(Exception):
    """A quota or policy forbids the operation -> 405."""


class BadRequest(Exception):
    """Malformed input -> 400."""


class Forbidden(Exception):
    """The caller is known but may not do this -> 403."""


class Conflict(Exception):
    """The operation clashes with one in progress -> 409."""


class ResourceNotAvailable(Exception):
    """A workspace resource is not importable yet -> 422."""


class VolumeNotReady(Exception):
    """The workspace volume is not bound yet -> 503, the client should retry."""
