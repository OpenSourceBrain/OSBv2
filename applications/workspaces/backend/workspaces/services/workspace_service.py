import threading

from django.db import transaction
from django.utils import timezone

from cloudharness import log as logger
from cloudharness.events.decorators import send_event

from workspaces import models
from workspaces.exceptions import (
    BadRequest,
    NotAllowed,
    NotAuthorized,
    NotFoundError,
    VolumeNotReady,
)
from workspaces.helpers.filtering import paginate_envelope, workspace_search_qs
from workspaces.schema import (
    ResourceStatus,
    ResourceType,
    VolumeStorage,
    Workspace,
    WorkspaceCollaborator,
    WorkspaceImage,
    WorkspaceResource,
)
from workspaces.services import user_service, workspace_resource_service
from workspaces.services import workflow_service
from workspaces.services.auth import is_administrator, keycloak_user_id, owner_for_create
from workspaces.services.kubernetes_service import (
    create_volume,
    delete_volume,
    volume_is_ready,
    wait_for_volume_ready,
)
from workspaces.services.quota_service import get_max_workspaces_for_user, get_pvc_size
from workspaces.services.tag_service import (
    get_or_create_tags,
    ordered_tags,
    set_tags,
    tag_links_prefetch,
)
from workspaces.utils import get_pvc_name
from workspaces.utils.images import WORKSPACES_DIR, delete_folder

# Per-process guard so repeated reads of the same workspace (e.g. the portal's
# polling loop) don't each spawn a thread + Kubernetes API call for a volume we
# have already ensured this process lifetime.
_ensured_volumes = set()
_ensured_volumes_lock = threading.Lock()


def _prefetch(qs):
    return qs.select_related("storage").prefetch_related(
        tag_links_prefetch(models.Workspace), "gallery", "collaborators", "resources"
    )


def _queryset():
    return _prefetch(models.Workspace.objects.all())


def to_dto(workspace: models.Workspace) -> Workspace:
    return Workspace(
        id=workspace.id,
        name=workspace.name,
        description=workspace.description,
        timestamp_created=workspace.timestamp_created,
        timestamp_updated=workspace.timestamp_updated,
        last_opened_resource_id=workspace.last_opened_resource_id,
        thumbnail=workspace.thumbnail,
        gallery=[
            WorkspaceImage(id=image.id, image=image.image)
            for image in sorted(workspace.gallery.all(), key=lambda image: image.id)
        ],
        user_id=workspace.user_id,
        publicable=workspace.publicable,
        featured=workspace.featured,
        license=workspace.license,
        collaborators=[
            WorkspaceCollaborator(id=c.id, user_id=c.user_id)
            for c in sorted(workspace.collaborators.all(), key=lambda c: c.id)
        ],
        storage=VolumeStorage(id=workspace.storage.id, name=workspace.storage.name)
        if workspace.storage
        else None,
        tags=ordered_tags(workspace),
        # The Flask app listed resources in the table's physical order, which
        # moves a row to the end whenever it is updated; id order is stable.
        resources=[
            workspace_resource_service.to_dto(r)
            for r in sorted(workspace.resources.all(), key=lambda r: r.id)
        ],
        user=user_service.get_user_cached(workspace.user_id)
        if workspace.user_id
        else None,
    )


# ---------------------------------------------------------------------------
# Authorization and quota
# ---------------------------------------------------------------------------


def is_authorized(workspace, user_id) -> bool:
    if not workspace:
        return False
    return bool(
        workspace.publicable
        or (workspace.user_id and workspace.user_id == user_id)
        or is_administrator(user_id)
    )


def can_write(workspace, user_id) -> bool:
    """Only the owner or an administrator may modify a workspace."""
    if not workspace:
        return False
    return bool(
        (workspace.user_id and workspace.user_id == user_id)
        or is_administrator(user_id)
    )


def check_max_num_workspaces_per_user(user_id):
    if is_administrator(user_id):
        return
    current = models.Workspace.objects.filter(user_id=user_id).count()
    maximum = get_max_workspaces_for_user(user_id)
    if current >= maximum:
        raise NotAllowed(f"Max number of {maximum} workspaces limit exceeded")


# ---------------------------------------------------------------------------
# Volumes
# ---------------------------------------------------------------------------


def get_workspace_volume_size(request):
    # Place to change whenever we implement user or workspace based sizing.
    return get_pvc_size(keycloak_user_id(request))


def ensure_volume(request, workspace):
    """Ensure the workspace volume exists, creating it if missing.

    ``create_volume`` is idempotent, so this repairs a workspace whose volume
    was never created, deleted, or migrated from an older deployment.
    """
    create_volume(
        name=get_pvc_name(workspace.id), size=get_workspace_volume_size(request)
    )


def ensure_volume_background(request, workspace):
    """Best-effort, non-blocking volume creation used on plain workspace reads.

    Viewing a workspace must never block on (or fail because of) the
    Kubernetes/NFS API. Only the owner's own read triggers creation, sized from
    their quota; a non-owner viewing a public workspace must not create a PVC
    sized from their own quota (a missing volume is still repaired
    synchronously when the workspace is opened).
    """
    user_id = keycloak_user_id(request)
    if workspace.user_id and workspace.user_id != user_id:
        return

    with _ensured_volumes_lock:
        if workspace.id in _ensured_volumes:
            return
        _ensured_volumes.add(workspace.id)

    # Size is computed up-front because it depends on the current request
    # context (it is read from the authenticated user's quota).
    name = get_pvc_name(workspace.id)
    size = get_workspace_volume_size(request)

    def _create():
        try:
            create_volume(name=name, size=size)
        except Exception:
            logger.warning("Background volume creation failed for %s", name, exc_info=True)
            # Let a later read retry rather than leaving it marked ensured.
            with _ensured_volumes_lock:
                _ensured_volumes.discard(workspace.id)

    threading.Thread(target=_create, daemon=True).start()


def ensure_volume_ready(request, workspace, timeout=5) -> bool:
    """Ensure the volume exists and is bound, blocking up to ``timeout`` seconds.

    Returns False if it is still not ready, so the caller can surface a
    temporary error instead of spawning a pod whose volume would fail to mount.
    """
    name = get_pvc_name(workspace.id)
    # Common case: already bound — no create, no wait.
    if volume_is_ready(name):
        return True
    ensure_volume(request, workspace)
    return wait_for_volume_ready(name, timeout=timeout)


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------


def get_entity(workspace_id):
    return _queryset().filter(id=workspace_id).first()


def get(request, workspace_id) -> Workspace:
    """Read a workspace, appending the synthetic rows that report import progress."""
    user_id = keycloak_user_id(request)
    workspace = get_entity(workspace_id)
    # A missing workspace is reported as unauthorized, as the Flask app did, so
    # that the existence of private workspaces is not leaked.
    if not is_authorized(workspace, user_id):
        raise NotAuthorized("Access to the requested resources not authorized")

    dto = to_dto(workspace)

    # The placeholders carry no status, as in the Flask app: the portal keeps
    # polling while a resource is pending, and only real resources should
    # drive that.
    if any(r.status == ResourceStatus.p for r in dto.resources or []):
        dto.resources.append(
            WorkspaceResource(
                id=-1,
                name="Importing resources into workspace",
                status=None,
                origin={"path": "Importing resources"},
                resource_type=ResourceType.u,
                workspace_id=dto.id,
            )
        )
    else:
        try:
            for workflow in workflow_service.get_workspace_workflows(dto.id):
                try:
                    progress = f"Importing resources, progress {workflow.raw.status.progress}".replace(
                        "/", " of "
                    )
                    dto.resources.append(
                        WorkspaceResource(
                            id=-1,
                            name="Refreshing resources",
                            status=None,
                            origin={"path": progress},
                            resource_type=ResourceType.u,
                            workspace_id=dto.id,
                        )
                    )
                except Exception:
                    # Probably not a workspace import workflow job -> skip it.
                    logger.exception(
                        "Error checking workflow for workspace %s", dto.id
                    )
        except Exception as e:
            logger.exception("Error checking workflows for workspace %s: %s", dto.id, e)

    return dto


def search(request, page=1, per_page=20, q=None, tags=None):
    from workspaces.utils.qparser import parse_q

    user_id = keycloak_user_id(request)
    filters = parse_q(q, models.Workspace) if q else None

    show_all = False
    if user_id is not None:
        # Administrators see every workspace, other users only their own and
        # the ones shared with them.
        show_all = is_administrator(user_id)

    qs = workspace_search_qs(
        models.Workspace, filters, tags=tags, user_id=user_id, show_all=show_all
    )
    return paginate_envelope(_prefetch(qs), page, per_page, "workspaces", to_dto)


# ---------------------------------------------------------------------------
# Mutations
# ---------------------------------------------------------------------------


def _apply_scalars(workspace: models.Workspace, payload: Workspace):
    workspace.name = payload.name
    workspace.description = payload.description
    workspace.publicable = bool(payload.publicable)
    workspace.featured = bool(payload.featured)
    workspace.license = payload.license
    if payload.thumbnail is not None:
        workspace.thumbnail = payload.thumbnail
    if payload.last_opened_resource_id is not None:
        workspace.last_opened_resource_id = payload.last_opened_resource_id
    if payload.storage is not None and payload.storage.id is not None:
        workspace.storage = models.VolumeStorage.objects.filter(
            id=payload.storage.id
        ).first()


def _sync_children(workspace: models.Workspace, payload: Workspace):
    """Make the gallery and collaborator lists match the payload."""
    if payload.gallery is not None:
        keep = []
        for image in payload.gallery:
            row = (
                models.WorkspaceImage.objects.filter(
                    id=image.id, workspace=workspace
                ).first()
                if image.id
                else None
            )
            if row is None:
                row = models.WorkspaceImage.objects.create(
                    image=image.image, workspace=workspace
                )
            else:
                row.image = image.image
                row.save(update_fields=["image"])
            keep.append(row.id)
        workspace.gallery.exclude(id__in=keep).delete()

    if payload.collaborators is not None:
        keep = []
        for collaborator in payload.collaborators:
            row = (
                models.WorkspaceCollaborator.objects.filter(
                    id=collaborator.id, workspace=workspace
                ).first()
                if collaborator.id
                else None
            )
            if row is None:
                row = models.WorkspaceCollaborator.objects.create(
                    user_id=collaborator.user_id, workspace=workspace
                )
            else:
                row.user_id = collaborator.user_id
                row.save(update_fields=["user_id"])
            keep.append(row.id)
        workspace.collaborators.exclude(id__in=keep).delete()


@send_event(message_type="workspace", operation="create")
def create(request, payload: Workspace) -> Workspace:
    user_id = owner_for_create(request, payload.user_id)
    check_max_num_workspaces_per_user(user_id)

    if payload.id is not None and models.Workspace.objects.filter(id=payload.id).exists():
        raise BadRequest(f"Workspace with id {payload.id} already exists.")

    now = timezone.now()
    with transaction.atomic():
        workspace = models.Workspace(
            user_id=user_id, timestamp_created=now, timestamp_updated=now
        )
        _apply_scalars(workspace, payload)
        workspace.save()

        set_tags(workspace, get_or_create_tags(payload.tags))
        _sync_children(workspace, payload)

        created_resources = [
            workspace_resource_service.create(resource, workspace_id=workspace.id)
            for resource in payload.resources or []
        ]

    ensure_volume(request, workspace)

    for resource in created_resources:
        workspace_resource_service.handle_resource_data(resource)

    return to_dto(get_entity(workspace.id))


def update(request, workspace_id, payload: Workspace) -> Workspace:
    user_id = keycloak_user_id(request)
    workspace = get_entity(workspace_id)
    if workspace is None:
        raise NotFoundError(f"Workspace with id {workspace_id} not found.")
    if not can_write(workspace, user_id):
        raise NotAuthorized("Access to the requested resources not authorized")

    with transaction.atomic():
        _apply_scalars(workspace, payload)
        if payload.user_id:
            workspace.user_id = payload.user_id
        workspace.timestamp_updated = timezone.now()
        workspace.save()

        if payload.tags is not None:
            set_tags(workspace, get_or_create_tags(payload.tags))
        _sync_children(workspace, payload)

    # Resources are deliberately not touched here: they are managed through the
    # workspaceresource endpoints and the workspace scan job.
    return to_dto(get_entity(workspace_id))


def delete(request, workspace_id):
    user_id = keycloak_user_id(request)
    workspace = get_entity(workspace_id)
    if workspace is None:
        raise NotFoundError(f"Workspace with id {workspace_id} not found.")
    if not can_write(workspace, user_id):
        raise NotAuthorized("Access to the requested resources not authorized")

    workflow_service.delete_workspace_workflows(workspace_id)

    logger.info("deleting workspace %s", workspace_id)
    workspace.delete()

    try:
        delete_volume(get_pvc_name(workspace_id))
    except Exception:
        logger.warning("Could not delete volume for workspace %s", workspace_id, exc_info=True)

    delete_folder(workspace_id, WORKSPACES_DIR)


@send_event(message_type="workspace", operation="create")
def clone(request, workspace_id) -> Workspace:
    user_id = keycloak_user_id(request)

    source = get_entity(workspace_id)
    if source is None:
        raise NotFoundError(f"Cannot clone workspace with id {workspace_id}: not found.")
    # The Flask app cloned any workspace, private ones included: only a
    # workspace the caller may read can be copied. Checked before the quota so
    # the answer does not depend on how many workspaces the caller owns.
    if not is_authorized(source, user_id):
        raise NotAuthorized("Access to the requested resources not authorized")
    check_max_num_workspaces_per_user(user_id)

    now = timezone.now()
    with transaction.atomic():
        clone_ws = models.Workspace.objects.create(
            name=f"Clone of {source.name}",
            description=source.description,
            license=source.license,
            thumbnail=source.thumbnail,
            storage=source.storage,
            user_id=user_id,
            publicable=False,
            featured=False,
            timestamp_created=now,
            timestamp_updated=now,
        )
        # Tags are shared with the source; gallery images and collaborators are
        # not copied — they belong to the original workspace.
        set_tags(clone_ws, [link.tag for link in sorted(source.workspacetag_set.all(), key=lambda link: link.id)])

    ensure_volume(request, clone_ws)
    workflow_service.clone_workspaces_content(workspace_id, clone_ws.id)

    return to_dto(get_entity(clone_ws.id))


def open_workspace(request, workspace_id):
    """Make sure the workspace volume is mountable before the app iframe opens."""
    user_id = keycloak_user_id(request)
    workspace = get_entity(workspace_id)
    # Fetch and authorize separately so a missing workspace stays a 404 instead
    # of collapsing into a 401.
    if workspace is None:
        raise NotFoundError(f"Workspace with id {workspace_id} not found.")
    if not is_authorized(workspace, user_id):
        raise NotAuthorized("Access to the requested resources not authorized")

    if not ensure_volume_ready(request, workspace, timeout=5):
        raise VolumeNotReady(
            "The workspace volume is not ready yet. Please retry in a few seconds."
        )
    return {"status": "ready", "workspace_id": workspace_id}
