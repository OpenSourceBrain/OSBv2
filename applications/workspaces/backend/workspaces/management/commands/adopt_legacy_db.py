"""Adopt the database created by the Flask/OpenAlchemy application, by hand.

The ``run-migrations`` init container (``locked_migrate --fake-initial``) does
this on every rollout, so this command is only needed to adopt a database
outside a deployment, e.g. a restored dump::

    python manage.py adopt_legacy_db              # adopt, then migrate --fake-initial
    python manage.py adopt_legacy_db --no-migrate # adopt the association tables only

It is idempotent and safe to re-run; a fresh database is simply migrated.
See ``workspaces.legacy_schema`` for what changes.
"""

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import connection

from workspaces.legacy_schema import adopt_association_tables


class Command(BaseCommand):
    help = "Prepare a legacy (OpenAlchemy) database and record the initial migration."

    def add_arguments(self, parser):
        parser.add_argument(
            "--no-migrate",
            action="store_true",
            help="Only adjust the association tables, do not run migrate.",
        )

    def handle(self, *args, **options):
        if options["no_migrate"]:
            if connection.vendor != "postgresql":
                self.stdout.write("Not a PostgreSQL database, nothing to adopt.")
                return
            if not adopt_association_tables(connection, self.stdout.write):
                self.stdout.write("Association tables already adopted, nothing to do.")
            return

        self.stdout.write("Adopting and applying migrations (--fake-initial)...")
        call_command("locked_migrate", fake_initial=True, stdout=self.stdout)
