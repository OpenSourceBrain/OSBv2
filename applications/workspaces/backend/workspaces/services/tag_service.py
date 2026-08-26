from workspaces import models
from workspaces.exceptions import BadRequest, NotFoundError
from workspaces.helpers.filtering import generic_search_qs, paginate_envelope
from workspaces.schema import Tag as TagSchema


def to_dto(tag: models.Tag) -> TagSchema:
    return TagSchema(id=tag.id, tag=tag.tag)


def search(request, page=1, per_page=20, q=None):
    from workspaces.utils.qparser import parse_q

    filters = parse_q(q, models.Tag) if q else None
    qs = generic_search_qs(models.Tag, filters)
    return paginate_envelope(qs, page, per_page, "tags", to_dto)


def get(request, tag_id) -> TagSchema:
    tag = models.Tag.objects.filter(id=tag_id).first()
    if tag is None:
        raise NotFoundError(f"tag with id {tag_id} not found.")
    return to_dto(tag)


def create(request, payload: TagSchema) -> TagSchema:
    if payload.id is not None and models.Tag.objects.filter(id=payload.id).exists():
        raise BadRequest(f"Tag with id {payload.id} already exists.")
    tag = models.Tag.objects.create(tag=payload.tag)
    return to_dto(tag)


def update(request, tag_id, payload: TagSchema) -> TagSchema:
    tag = models.Tag.objects.filter(id=tag_id).first()
    if tag is None:
        raise NotFoundError(f"tag with id {tag_id} not found.")
    tag.tag = payload.tag
    tag.save()
    return to_dto(tag)


def delete(request, tag_id):
    tag = models.Tag.objects.filter(id=tag_id).first()
    if tag is None:
        raise NotFoundError(f"tag with id {tag_id} not found.")
    tag.delete()


def get_or_create_tags(tags) -> list:
    """Resolve incoming tags to rows, reusing an existing tag with the same name.

    Mirrors the legacy ``TagRepository.get_tags_daos``, which kept the tag table
    free of duplicates.
    """
    resolved = []
    for tag in tags or []:
        name = tag.tag if hasattr(tag, "tag") else tag.get("tag")
        if not name:
            continue
        existing = models.Tag.objects.filter(tag=name).first()
        resolved.append(existing or models.Tag.objects.create(tag=name))
    return resolved
