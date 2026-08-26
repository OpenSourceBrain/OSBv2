import time

from django.db import connection
from django.http import HttpRequest
from ninja import NinjaAPI
from ninja.operation import Operation

from workspaces.api import (
    osbrepository_router,
    tag_router,
    volumestorage_router,
    workspace_router,
    workspaceresource_router,
)
from workspaces.helpers.responses import add_exception_handlers


class WorkspacesAPI(NinjaAPI):
    def get_openapi_operation_id(self, operation: Operation) -> str:
        """Derive the operation id from the view function name alone.

        ``harness-generate`` strips the ``workspaces_api_`` prefix, so the
        exported ids are exactly the view function names and reproduce the
        operation ids the published clients were generated against. Ninja's
        default would additionally embed the router module name.
        """
        return f"workspaces_api_{operation.view_func.__name__}"


api = WorkspacesAPI(
    title="OSB Workspaces manager API",
    version="0.2.0",
    description="Opensource Brain Platform - Reference Workspaces manager API",
)

add_exception_handlers(api)


@api.get("/ping", response={200: float}, tags=["test"], include_in_schema=False)
def ping(request: HttpRequest):
    return time.time()


@api.get(
    "/live",
    response={200: str},
    tags=["k8s"],
    openapi_extra={"responses": {"500": {"description": "Application is not healthy"}}},
    summary="Test if application is healthy",
)
def live(request: HttpRequest):
    return "OK"


@api.get(
    "/ready",
    response={200: str},
    tags=["k8s"],
    openapi_extra={"responses": {"500": {"description": "Application is not ready yet"}}},
    summary="Test if application is ready to take requests",
)
def ready(request: HttpRequest):
    # Unlike the Flask stub this actually checks the database, so a pod whose
    # database is unreachable is taken out of the load balancer.
    connection.ensure_connection()
    return "OK"


api.add_router("/workspace", workspace_router.router, tags=["rest"])
api.add_router("/workspaceresource", workspaceresource_router.router, tags=["rest"])
api.add_router("/osbrepository", osbrepository_router.router, tags=["rest"])
api.add_router("/volumestorage", volumestorage_router.router, tags=["rest"])
api.add_router("/tag", tag_router.router, tags=["rest"])
