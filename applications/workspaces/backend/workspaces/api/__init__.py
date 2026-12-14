import time

from django.db import connection
from django.http import HttpRequest
from ninja import NinjaAPI
from ninja.operation import Operation

from workspaces.api import (
    dandi_router,
    osbrepository_router,
    tag_router,
    volumestorage_router,
    workspace_router,
    workspaceresource_router,
)
from workspaces.api.docs import doc_responses
from workspaces.api.security import bearer_auth
from workspaces.exceptions import NotAuthorized
from workspaces.helpers.responses import add_exception_handlers
from workspaces.schema import UserResourceCounts
from workspaces.services import admin_service
from workspaces.services.auth import is_administrator, keycloak_user_id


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


@api.get(
    "/user-resource-counts",
    response={200: UserResourceCounts},
    auth=bearer_auth,
    tags=["rest"],
    openapi_extra=doc_responses({401: "The user is not authorized."}),
    summary="Per-user workspace and repository counts (admin only).",
    description="Per-user workspace and repository counts.",
)
def user_resource_counts(request: HttpRequest):
    user_id = keycloak_user_id(request)
    # Counts include private resources: administrators only, refused with a 401
    # as the Flask app did.
    if not is_administrator(user_id):
        raise NotAuthorized("User not authorized")
    return admin_service.get_user_resource_counts()


api.add_router("/workspace", workspace_router.router, tags=["rest"])
api.add_router("/workspaceresource", workspaceresource_router.router, tags=["rest"])
api.add_router("/osbrepository", osbrepository_router.router, tags=["rest"])
api.add_router("/volumestorage", volumestorage_router.router, tags=["rest"])
api.add_router("/tag", tag_router.router, tags=["rest"])
api.add_router("/dandi", dandi_router.router)
