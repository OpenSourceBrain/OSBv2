import json
import os

from django.db import transaction
from django.utils import timezone

from cloudharness import log as logger

from workspaces import models
from workspaces.exceptions import NotFoundError, ResourceNotAvailable
from workspaces.schema import (
    ResourceOrigin,
    ResourceStatus,
    ResourceType,
    WorkspaceResource,
)
from workspaces.utils import guess_resource_type


def to_dto(resource: models.WorkspaceResource) -> WorkspaceResource:
    origin = None
    if resource.origin:
        try:
            origin_dict = json.loads(resource.origin)
        except (TypeError, ValueError):
            origin_dict = None
        if isinstance(origin_dict, dict):
            # Older rows stored the path under a `folder` key.
            if origin_dict.get("folder") is not None:
                origin_dict["path"] = origin_dict.pop("folder")
            origin = ResourceOrigin(**origin_dict)

    path = resource.folder
    if not path:
        # Only reachable for rows written before `folder` was always populated.
        path = resource.name
        if guess_resource_type(path) is None and origin is not None and origin.path:
            path = os.path.join(path, os.path.basename(origin.path.split("?")[0]))

    return WorkspaceResource(
        id=resource.id,
        name=resource.name,
        status=resource.status,
        timestamp_created=resource.timestamp_created,
        timestamp_updated=resource.timestamp_updated,
        timestamp_last_opened=resource.timestamp_last_opened,
        # Older rows may predate the column's default.
        resource_type=resource.resource_type or ResourceType.g,
        workspace_id=resource.workspace_id,
        origin=origin,
        path=path,
    )


def _enum_value(value, default):
    if value is None:
        return default
    return getattr(value, "value", value)


def _resource_fields(payload: WorkspaceResource, workspace_id=None) -> dict:
    """Map an API payload onto column values (`path` is stored as `folder`)."""
    origin_json = None
    resource_type = payload.resource_type
    if payload.origin is not None:
        origin_dict = payload.origin.model_dump(exclude_none=True, mode="json")
        origin_json = json.dumps(origin_dict)
        if not resource_type or resource_type == "u":
            guessed = guess_resource_type(origin_dict.get("path"))
            if guessed:
                resource_type = guessed

    folder = payload.path or payload.name

    return {
        "name": payload.name,
        "status": _enum_value(payload.status, ResourceStatus.p.value),
        "resource_type": _enum_value(resource_type, "u"),
        "origin": origin_json,
        "folder": folder,
        "workspace_id": workspace_id
        if workspace_id is not None
        else payload.workspace_id,
    }


def create(payload: WorkspaceResource, workspace_id=None) -> models.WorkspaceResource:
    now = timezone.now()
    fields = _resource_fields(payload, workspace_id)
    return models.WorkspaceResource.objects.create(
        timestamp_created=now, timestamp_updated=now, **fields
    )


def get(resource_id) -> models.WorkspaceResource:
    resource = models.WorkspaceResource.objects.filter(id=resource_id).first()
    if resource is None:
        raise NotFoundError(f"WorkspaceResource with id {resource_id} not found.")
    return resource


def update(resource_id, payload: WorkspaceResource) -> models.WorkspaceResource:
    resource = get(resource_id)
    for field, value in _resource_fields(payload, payload.workspace_id).items():
        if field == "workspace_id" and value is None:
            continue
        setattr(resource, field, value)
    resource.timestamp_updated = timezone.now()
    resource.save()
    return resource


def delete(resource_id):
    from workspaces.services import etl_service

    resource = get(resource_id)
    dto = to_dto(resource)
    resource.delete()
    etl_service.delete_workspace_resource(dto)


def open_resource(resource_id):
    """Register that a resource was opened.

    A resource that is not yet available cannot be opened; the legacy API
    answered 422 with this message and the portal surfaces it.
    """
    resource = get(resource_id)
    if resource.status != ResourceStatus.a.value:
        raise ResourceNotAvailable(
            f"WorkspaceResource with id {resource.id} is not yet available for "
            "opening. Please wait until the status is a(vailable)"
        )

    resource.timestamp_last_opened = timezone.now()
    resource.save(update_fields=["timestamp_last_opened"])

    workspace = resource.workspace
    if workspace is not None:
        workspace.last_opened_resource_id = resource.id
        workspace.save(update_fields=["last_opened_resource_id"])


def handle_resource_data(resource: models.WorkspaceResource):
    """Kick off the import workflow for a pending resource."""
    from workspaces.services import etl_service

    if resource.status == ResourceStatus.p.value and resource.origin:
        etl_service.copy_workspace_resource(to_dto(resource))


@transaction.atomic
def sync_resources(workspace_id, resources):
    """Reconcile the resources of a workspace against what the scan job found."""
    found_ids = []
    for resource_path in resources:
        wsr = models.WorkspaceResource.objects.filter(
            workspace_id=workspace_id, folder=resource_path
        ).first()

        if not wsr:
            filename = os.path.basename(resource_path)
            name = (
                filename
                if "index" not in filename
                else os.path.basename(os.path.dirname(resource_path))
            )
            resource_type = guess_resource_type(filename)
            wsr = models.WorkspaceResource.objects.create(
                name=name,
                folder=resource_path,
                origin=json.dumps({"path": resource_path}),
                status=ResourceStatus.p.value,
                resource_type=resource_type.value if resource_type else "u",
                workspace_id=workspace_id,
                timestamp_created=timezone.now(),
                timestamp_updated=timezone.now(),
            )
            logger.info(f"Created new workspace resource {resource_path}")

        found_ids.append(wsr.id)

        if wsr.status != ResourceStatus.a.value:
            wsr.status = ResourceStatus.a.value
            wsr.save(update_fields=["status"])

    models.WorkspaceResource.objects.filter(workspace_id=workspace_id).exclude(
        id__in=found_ids
    ).delete()
    logger.info(f"Workspace resources update done for workspace {workspace_id}")
