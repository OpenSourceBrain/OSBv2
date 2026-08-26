"""Search, filtering and pagination, reproducing the legacy repository queries.

The Flask app built these with SQLAlchemy ``union``/``intersect``; the same
semantics are expressed here as OR-ed ``Q`` objects (composable, unlike a
Django ``union()``) plus ``distinct()``, which the UNION provided implicitly.
"""

from typing import List, Optional

from django.core.paginator import EmptyPage, Paginator
from django.db.models import Q

from workspaces.exceptions import NotFoundError
from workspaces.utils.qparser import QFilter, like_to_regex


def filter_to_q(f: QFilter) -> Q:
    """Build a ``Q`` for one criterion."""
    if f.comparator == "like":
        return Q(**{f"{f.lookup}__iregex": like_to_regex(f.value)})
    if f.comparator in ("!", "not"):
        return ~Q(**{f.lookup: f.value})
    return Q(**{f.lookup: f.value})


def _or(filters: List[QFilter]) -> Optional[Q]:
    """OR the criteria together; ``None`` when there are none (a no-op filter)."""
    query = None
    for f in filters:
        query = filter_to_q(f) if query is None else query | filter_to_q(f)
    return query


def _apply_all(qs, filters: List[QFilter]):
    for f in filters:
        qs = qs.filter(filter_to_q(f))
    return qs


def _tags_from_search(filters: List[QFilter]) -> str:
    """Reuse the ``name`` criterion as a list of tag names to match."""
    for f in filters:
        if f.key == "name":
            return str(f.value).replace("+", "").replace("%", "")
    return ""


def _tag_name_q(search_tags: str) -> Q:
    names = [t for t in search_tags.split("+")]
    query = None
    for name in names:
        clause = Q(tags__tag__iexact=name)
        query = clause if query is None else query | clause
    return query if query is not None else Q(pk__in=[])


def _filter_by_tags(qs, tags: str):
    """AND semantics: every requested tag must be present."""
    for tag in tags.split("+"):
        qs = qs.filter(tags__tag__iexact=tag)
    return qs


def workspace_search_qs(
    model, filters: Optional[List[QFilter]], tags=None, user_id=None, show_all=False
):
    qs = model.objects.all()

    # --- visibility ---------------------------------------------------------
    explicit_publicable = filters and any(
        f.key == "publicable" and f.value for f in filters
    )
    if explicit_publicable:
        pass
    elif user_id is not None:
        if not show_all:
            qs = qs.filter(Q(user_id=user_id) | Q(collaborators__user_id=user_id))
    else:
        qs = qs.filter(publicable=True)

    if filters:
        qs = _apply_all(qs, [f for f in filters if f.key == "user_id"])

    # --- search criteria ----------------------------------------------------
    if not filters:
        if tags:
            qs = _filter_by_tags(qs, tags)
    else:
        name_description = _or(
            [f for f in filters if f.key in ("name", "description")]
        )
        # With no name/description criterion the union matched everything (the
        # old query OR-ed an empty clause list), so it restricts nothing here.
        if name_description is not None:
            tag_match = _tag_name_q(_tags_from_search(filters))
            qs = qs.filter(name_description | tag_match)

        if tags:
            qs = _filter_by_tags(qs, tags)

        qs = _apply_all(
            qs, [f for f in filters if f.key in ("publicable", "featured")]
        )

    return qs.order_by("-timestamp_updated").distinct()


def osbrepository_search_qs(
    model, filters: Optional[List[QFilter]], tags=None, types=None, user_id=None
):
    qs = model.objects.all()
    if user_id is not None:
        qs = qs.filter(user_id=user_id)

    if not filters:
        if tags:
            qs = _filter_by_tags(qs, tags)
    else:
        # Unlike workspaces, every criterion participates in the OR.
        all_criteria = _or(filters)
        if all_criteria is not None:
            tag_match = _tag_name_q(_tags_from_search(filters))
            qs = qs.filter(all_criteria | tag_match)
        if tags:
            qs = _filter_by_tags(qs, tags)

    if types is not None:
        query = None
        for content_type in types.split("+"):
            clause = Q(content_types__icontains=content_type)
            query = clause if query is None else query | clause
        if query is not None:
            qs = qs.filter(query)

    return qs.order_by("-timestamp_updated").distinct()


def generic_search_qs(model, filters: Optional[List[QFilter]]):
    qs = model.objects.all()
    if filters:
        qs = _apply_all(qs, filters)
    # Ordered so that paging is stable; these models have no timestamp to sort by.
    return qs.order_by("id")


def paginate_envelope(qs, page, per_page, plural_key, mapper):
    """Build the ``{pagination, <plural>}`` envelope the clients expect.

    An out-of-range page raises ``NotFoundError`` (404), matching
    flask-sqlalchemy's ``error_out=True``; the python client library pages until
    the API errors, so this is load-bearing.
    """
    page = int(page or 1)
    per_page = int(per_page or 20)
    if page < 1 or per_page < 1:
        raise NotFoundError("Page not found.")

    paginator = Paginator(qs, per_page)
    try:
        page_obj = paginator.page(page)
    except EmptyPage:
        raise NotFoundError("Page not found.")

    return {
        "pagination": {
            "current_page": page,
            "number_of_pages": paginator.num_pages,
            "total": paginator.count,
        },
        plural_key: [mapper(obj) for obj in page_obj.object_list],
    }
