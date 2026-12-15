"""Bring a database created by the Flask/OpenAlchemy application in line with the models.

Every legacy table already carries the names the Django models declare, so the
initial migration is recorded with ``migrate --fake-initial`` rather than run.
The one structural difference ``--fake-initial`` cannot see is in the tag
association tables (``workspace_tag``, ``osbrepository_tag``): OpenAlchemy
created them without a surrogate key (with no primary key at all, or with a
composite one), while the Django models address their rows by ``id``. Until the
column exists every query that loads tags fails with
``column workspace_tag.id does not exist``.

``adopt_association_tables`` adds that key. It runs on every rollout from
``locked_migrate`` (the ``run-migrations`` init container), before migrating,
and is a no-op once a table has the column or on a fresh database.
"""

from django.core.management.base import CommandError
from django.db import transaction

ASSOCIATION_TABLES = {
    "workspace_tag": ("workspace_id", "tag_id"),
    "osbrepository_tag": ("osbrepository_id", "tag_id"),
}


def _has_column(cursor, table, column):
    cursor.execute(
        """
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = current_schema() AND table_name = %s AND column_name = %s
        """,
        [table, column],
    )
    return cursor.fetchone() is not None


def _primary_key_constraint(cursor, table):
    cursor.execute(
        """
        SELECT conname FROM pg_constraint
        WHERE conrelid = %s::regclass AND contype = 'p'
        """,
        [f'"{table}"'],
    )
    row = cursor.fetchone()
    return row[0] if row else None


def _duplicate_pairs(cursor, table, columns):
    cols = ", ".join(columns)
    cursor.execute(
        f'SELECT count(*) FROM (SELECT {cols} FROM "{table}" '
        f"GROUP BY {cols} HAVING count(*) > 1) AS duplicates"
    )
    return cursor.fetchone()[0]


def adopt_association_tables(connection, write=lambda message: None):
    """Give the legacy tag association tables the surrogate key the models need.

    Each table is adopted in its own transaction, so a failure leaves it exactly
    as it was and the next run retries it. Returns the names of the tables that
    were changed.
    """
    if connection.vendor != "postgresql":
        return []

    adopted = []
    existing = set(connection.introspection.table_names())
    for table, columns in ASSOCIATION_TABLES.items():
        if table not in existing:
            continue  # a fresh database: migrate creates it
        with transaction.atomic(using=connection.alias), connection.cursor() as cursor:
            if _has_column(cursor, table, "id"):
                continue

            # The models declare (owner, tag) unique; a legacy table without a
            # primary key may hold the same link twice. Refuse rather than
            # delete rows during a rollout.
            duplicates = _duplicate_pairs(cursor, table, columns)
            if duplicates:
                cols = ", ".join(columns)
                raise CommandError(
                    f"{table}: {duplicates} ({cols}) pair(s) are stored more than once, "
                    f"so the unique constraint the models declare cannot be added. "
                    f"Remove the extra copies (keep one row per pair), then re-run."
                )

            write(f"{table}: adding surrogate key...")
            pk_name = _primary_key_constraint(cursor, table)
            if pk_name:
                cursor.execute(f'ALTER TABLE "{table}" DROP CONSTRAINT "{pk_name}"')
            cursor.execute(f'ALTER TABLE "{table}" ADD COLUMN id SERIAL PRIMARY KEY')
            # Keep the uniqueness the models (and a composite primary key) imply.
            cursor.execute(
                f'ALTER TABLE "{table}" ADD CONSTRAINT "{table}_uniq" '
                f"UNIQUE ({', '.join(columns)})"
            )
            write(f"{table}: adopted.")
            adopted.append(table)
    return adopted
