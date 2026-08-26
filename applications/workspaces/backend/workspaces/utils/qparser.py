"""Parser for the legacy ``q`` search mini-language.

Grammar (unchanged from the Flask app)::

    q=name__like=Work%+id__=1+tags[tag]=Tag

Criteria are separated by ``+`` and ANDed. Each criterion is
``field[__comparator]=value``. Supported comparators:

    ``=`` / ``==``   equality (the default)
    ``!`` / ``not``  inequality
    ``like``         case-insensitive match, implicitly wrapped in ``%…%``;
                     ``%`` and ``_`` inside the value keep their SQL LIKE
                     wildcard meaning.

A related field is addressed either as ``rel[field]`` or as
``rel__field__comparator``.
"""

import re
from dataclasses import dataclass
from typing import Any, List, Optional

from django.db import models as django_models

from workspaces.exceptions import BadRequest

RELATED_ATTR_RE = re.compile(r"(.*)\[(.*)\]")

TRUE_VALUES = ("TRUE", "1", "T")


@dataclass
class QFilter:
    field: str
    subfield: Optional[str]
    comparator: str
    value: Any

    @property
    def key(self) -> str:
        """Name the criterion is keyed by.

        For a related criterion this is the related column, mirroring the
        SQLAlchemy ``attr.key`` the old code branched on.
        """
        return self.subfield or self.field

    @property
    def lookup(self) -> str:
        return f"{self.field}__{self.subfield}" if self.subfield else self.field


def _model_field(model, name):
    try:
        return model._meta.get_field(name)
    except Exception:
        return None


def parse_q(q: str, model) -> List[QFilter]:
    """Parse a ``q`` string into filters. Raises ``BadRequest`` if malformed."""
    filters = []
    for criterion in q.strip().split("+"):
        criterion = criterion.strip()
        if not criterion:
            continue
        try:
            field_comparator, value = criterion.split("=")
        except ValueError:
            raise BadRequest(f"Malformed search criterion: {criterion!r}")

        parts = field_comparator.split("__")
        field = parts[0]
        comparator = parts[1] if len(parts) > 1 else "="
        subfield = None

        related = RELATED_ATTR_RE.match(field)
        if related:
            field, subfield = related.group(1), related.group(2)
        else:
            model_field = _model_field(model, field)
            if model_field is None:
                raise BadRequest(f"Unknown search field: {field!r}")
            if isinstance(model_field, django_models.BooleanField):
                value = value.upper() in TRUE_VALUES
            elif model_field.is_relation:
                # `rel__field[__comparator]` form
                subfield = parts[1] if len(parts) > 1 else None
                comparator = parts[2] if len(parts) > 2 else "="
                if subfield is None:
                    raise BadRequest(f"Missing related field for {field!r}")

        filters.append(QFilter(field, subfield, comparator, value))
    return filters


def like_to_regex(value: str) -> str:
    """Translate a SQL LIKE pattern into an (unanchored) regex.

    The old query wrapped the value in ``%…%`` and handed it to ``ILIKE``, so
    the regex is deliberately unanchored and ``%``/``_`` keep wildcard meaning.
    """
    out = []
    for char in str(value):
        if char == "%":
            out.append(".*")
        elif char == "_":
            out.append(".")
        else:
            out.append(re.escape(char))
    return "".join(out)
