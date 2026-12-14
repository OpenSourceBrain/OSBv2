"""Search, filtering and pagination, reproducing the legacy repository queries.

The Flask app built these with SQLAlchemy ``union``/``intersect``; the same
semantics are expressed here as OR-ed ``Q`` objects (composable, unlike a
Django ``union()``) plus ``distinct()``, which the UNION provided implicitly.
"""

from typing import List, Optional

import math

from django.db.models import Q

from workspaces.exceptions import PageNotFound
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

    Reproduces flask-sqlalchemy's ``paginate()`` (``error_out=True``), which the
    clients were written against:

    - a page before the first, a negative page size or a page past the last one
      is a 404 — the python client library pages until the API errors, so this
      is load-bearing;
    - an empty result is still a valid first page, with ``number_of_pages: 0``;
    - a page size of 0 returns no items and ``number_of_pages: 0``.
    """
    page = 1 if page is None else int(page)
    per_page = 20 if per_page is None else int(per_page)
    if page < 1 or per_page < 0:
        raise PageNotFound()

    offset = (page - 1) * per_page
    items = list(qs[offset : offset + per_page]) if per_page else []
    if not items and page != 1:
        raise PageNotFound()
    total = qs.count()

    return {
        "pagination": {
            "current_page": page,
            "number_of_pages": int(math.ceil(total / per_page)) if per_page else 0,
            "total": total,
        },
        plural_key: [mapper(obj) for obj in items],
    }
