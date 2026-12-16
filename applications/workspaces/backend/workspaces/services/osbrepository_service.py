from django.db import transaction
from django.utils import timezone

from cloudharness.events.decorators import send_event

from workspaces import models
from workspaces.exceptions import BadRequest, NotAuthorized, NotFoundError
from workspaces.helpers.filtering import osbrepository_search_qs, paginate_envelope
from workspaces.schema import OSBRepository
from workspaces.services import osbrepository_adapters, user_service
from workspaces.services.auth import is_administrator, keycloak_user_id, owner_for_create
from workspaces.services.tag_service import (
    get_or_create_tags,
    ordered_tags,
    set_tags,
    tag_links_prefetch,
)


def _queryset():
    return models.OSBRepository.objects.prefetch_related(tag_links_prefetch(models.OSBRepository))


def to_dto(repository: models.OSBRepository) -> OSBRepository:
    return OSBRepository(
        id=repository.id,
        name=repository.name,
        summary=repository.summary,
        repository_type=repository.repository_type,
        content_types=repository.content_types,
        auto_sync=repository.auto_sync,
        uri=repository.uri,
        default_context=repository.default_context,
        thumbnail=repository.thumbnail,
        user_id=repository.user_id,
        timestamp_created=repository.timestamp_created,
        timestamp_updated=repository.timestamp_updated,
        tags=ordered_tags(repository),
        content_types_list=[
            t for t in (repository.content_types or "").split(",") if t
        ],
        user=user_service.get_user_cached(repository.user_id)
        if repository.user_id
        else None,
    )


def can_write(repository, user_id) -> bool:
    if not repository:
        return False
    return bool(
        (repository.user_id and repository.user_id == user_id)
        or is_administrator(user_id)
    )


def get_entity(repository_id):
    return _queryset().filter(id=repository_id).first()


def repository_type(repository_id):
    """The repository's type, or None if there is no such repository."""
    return models.OSBRepository.objects.filter(id=repository_id).values_list("repository_type", flat=True).first()


def get(request, repository_id, context=None, auth_token=None) -> OSBRepository:
    """Read a repository, enriched with data fetched live from the provider, with ``auth_token`` if given."""
    repository = get_entity(repository_id)
    if repository is None:
        raise NotFoundError(f"osbrepository with id {repository_id} not found.")

    # Normalizes the stored uri onto the in-memory instance.
    osbrepository_adapters.adapter_for(repository, auth_token=auth_token)
    dto = to_dto(repository)

    dto.context_resources = osbrepository_adapters.get_resources(
        osbrepository=dto, osbrepository_id=repository_id, context=context, auth_token=auth_token
    )
    dto.contexts = osbrepository_adapters.get_contexts(
        uri=dto.uri, repository_type=dto.repository_type, auth_token=auth_token
    )
    dto.description = osbrepository_adapters.get_description(
        osbrepository=dto, context=context, auth_token=auth_token
    )
    return dto


def search(request, page=1, per_page=20, q=None, tags=None, types=None, user_id=None):
    from workspaces.utils.qparser import parse_q

    filters = parse_q(q, models.OSBRepository) if q else None
    qs = osbrepository_search_qs(
        models.OSBRepository, filters, tags=tags, types=types, user_id=user_id
    ).prefetch_related(tag_links_prefetch(models.OSBRepository))
    return paginate_envelope(qs, page, per_page, "osbrepositories", to_dto)


def _content_types(payload: OSBRepository) -> str:
    """Prefer the list form, falling back to the plain string.

    The Flask app required ``content_types_list`` and raised a KeyError (500)
    without it.
    """
    if payload.content_types_list:
        return ",".join(
            getattr(t, "value", t) for t in payload.content_types_list
        )
    return payload.content_types


def _apply_scalars(repository: models.OSBRepository, payload: OSBRepository):
    repository.name = payload.name
    repository.summary = payload.summary
    repository.repository_type = getattr(
        payload.repository_type, "value", payload.repository_type
    )
    repository.content_types = _content_types(payload)
    repository.auto_sync = bool(payload.auto_sync)
    repository.uri = payload.uri
    repository.default_context = payload.default_context
    if payload.thumbnail is not None:
        repository.thumbnail = payload.thumbnail


@send_event(message_type="osbrepository", operation="create")
def create(request, payload: OSBRepository) -> OSBRepository:
    if payload.id is not None and models.OSBRepository.objects.filter(
        id=payload.id
    ).exists():
        raise BadRequest(f"OSBRepository with id {payload.id} already exists.")

    now = timezone.now()
    with transaction.atomic():
        repository = models.OSBRepository(
            user_id=owner_for_create(request, payload.user_id),
            timestamp_created=now,
            timestamp_updated=now,
        )
        _apply_scalars(repository, payload)
        repository.save()
        set_tags(repository, get_or_create_tags(payload.tags))

    return to_dto(get_entity(repository.id))


def update(request, repository_id, payload: OSBRepository) -> OSBRepository:
    user_id = keycloak_user_id(request)
    repository = get_entity(repository_id)
    if repository is None:
        raise NotFoundError(f"osbrepository with id {repository_id} not found.")
    if not can_write(repository, user_id):
        raise NotAuthorized("Access to the requested resources not authorized")

    with transaction.atomic():
        _apply_scalars(repository, payload)
        if payload.user_id:
            repository.user_id = payload.user_id
        repository.timestamp_updated = timezone.now()
        repository.save()
        if payload.tags is not None:
            set_tags(repository, get_or_create_tags(payload.tags))

    return to_dto(get_entity(repository_id))


def delete(request, repository_id):
    user_id = keycloak_user_id(request)
    repository = get_entity(repository_id)
    if repository is None:
        raise NotFoundError(f"osbrepository with id {repository_id} not found.")
    if not can_write(repository, user_id):
        raise NotAuthorized("Access to the requested resources not authorized")
    repository.delete()
