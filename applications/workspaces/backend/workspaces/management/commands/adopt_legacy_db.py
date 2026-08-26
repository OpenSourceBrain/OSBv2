"""Adopt the database created by the Flask/OpenAlchemy application.

Every legacy table already carries the names the Django models declare, so the
initial migration can simply be recorded rather than run. The one structural
difference is the tag association tables: OpenAlchemy gave them a composite
primary key and no surrogate key, which a Django model cannot address, so an
``id`` column is added first.

Run once per existing database, before the application serves traffic::

    python manage.py adopt_legacy_db

It is idempotent and safe to re-run; a fresh database is simply migrated.
"""

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import connection

ASSOCIATION_TABLES = {
    "workspace_tag": ("workspace_id", "tag_id"),
    "osbrepository_tag": ("osbrepository_id", "tag_id"),
}


def _table_exists(cursor, table):
    return table in connection.introspection.table_names()


def _has_column(cursor, table, column):
    cursor.execute(
        """
        SELECT 1 FROM information_schema.columns
        WHERE table_name = %s AND column_name = %s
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
        [table],
    )
    row = cursor.fetchone()
    return row[0] if row else None


class Command(BaseCommand):
    help = "Prepare a legacy (OpenAlchemy) database and record the initial migration."

    def add_arguments(self, parser):
        parser.add_argument(
            "--no-migrate",
            action="store_true",
            help="Only adjust the association tables, do not run migrate.",
        )

    def handle(self, *args, **options):
        if connection.vendor != "postgresql":
            self.stdout.write(
                "Not a PostgreSQL database, skipping association table adoption."
            )
        else:
            with connection.cursor() as cursor:
                for table, columns in ASSOCIATION_TABLES.items():
                    self._adopt_association_table(cursor, table, columns)

        if not options["no_migrate"]:
            self.stdout.write("Applying migrations (--fake-initial)...")
            call_command("migrate", fake_initial=True)

    def _adopt_association_table(self, cursor, table, columns):
        if not _table_exists(cursor, table):
            self.stdout.write(f"{table}: absent, will be created by migrate.")
            return

        if _has_column(cursor, table, "id"):
            self.stdout.write(f"{table}: already has an id column, nothing to do.")
            return

        self.stdout.write(f"{table}: adding surrogate key...")
        pk_name = _primary_key_constraint(cursor, table)
        if pk_name:
            cursor.execute(f'ALTER TABLE "{table}" DROP CONSTRAINT "{pk_name}"')
        cursor.execute(f'ALTER TABLE "{table}" ADD COLUMN id SERIAL PRIMARY KEY')
        # Keep the uniqueness the composite primary key used to guarantee.
        cursor.execute(
            f'ALTER TABLE "{table}" ADD CONSTRAINT "{table}_uniq" '
            f'UNIQUE ({", ".join(columns)})'
        )
        self.stdout.write(self.style.SUCCESS(f"{table}: adopted."))
