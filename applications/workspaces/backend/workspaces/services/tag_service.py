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


def ordered_tags(instance) -> list:
    """The tags of a workspace or repository, in the order they were attached.

    That is the order the Flask application listed them in (the association
    table's), and the portal shows them in that order. Reads the association
    rows prefetched by ``tag_links_prefetch``.
    """
    links = (
        instance.workspacetag_set.all()
        if isinstance(instance, models.Workspace)
        else instance.osbrepositorytag_set.all()
    )
    return [TagSchema(id=link.tag.id, tag=link.tag.tag) for link in sorted(links, key=lambda link: link.id)]


def tag_links_prefetch(model):
    """Prefetch the association rows (with their tag) that ``ordered_tags`` reads."""
    from django.db.models import Prefetch

    if model is models.Workspace:
        return Prefetch("workspacetag_set", queryset=models.WorkspaceTag.objects.select_related("tag"))
    return Prefetch("osbrepositorytag_set", queryset=models.OSBRepositoryTag.objects.select_related("tag"))


def set_tags(instance, tags):
    """Attach exactly ``tags`` to a workspace or repository, in their order.

    Unlike ``instance.tags.set()``, which inserts the new links from a set, the
    links of new tags are created one by one so their ids keep the order
    ``ordered_tags`` lists them in. Links to tags that stay are left alone.
    """
    if isinstance(instance, models.Workspace):
        link_model, owner_field = models.WorkspaceTag, "workspace"
    else:
        link_model, owner_field = models.OSBRepositoryTag, "osbrepository"
    wanted = []
    for tag in tags:
        if tag.id not in wanted:
            wanted.append(tag.id)
    link_model.objects.filter(**{owner_field: instance}).exclude(tag_id__in=wanted).delete()
    existing = set(link_model.objects.filter(**{owner_field: instance}).values_list("tag_id", flat=True))
    for tag_id in wanted:
        if tag_id not in existing:
            link_model.objects.create(**{owner_field: instance, "tag_id": tag_id})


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
