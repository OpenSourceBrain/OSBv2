"""``migrate``, serialized across replicas, after adopting a legacy database.

This is what the ``run-migrations`` init container runs on every rollout
(``manage.py locked_migrate --fake-initial``, see ``deploy/values.yaml``). On an
existing Flask/OpenAlchemy database it first gives the tag association tables
the surrogate key the models need (``workspaces.legacy_schema``): without it
``--fake-initial`` records the initial migration as applied, the pod starts, and
every request that loads tags fails with ``column workspace_tag.id does not
exist``.
"""

from django.core.management.commands.migrate import Command as MigrateCommand
from django.db import connections

from workspaces.legacy_schema import adopt_association_tables

LOCK_ID = 42


class Command(MigrateCommand):
    help = "Adopt a legacy database if needed, then migrate, one replica at a time."

    def handle(self, *args, **options):
        connection = connections[options["database"]]
        if connection.vendor != "postgresql":
            return super().handle(*args, **options)

        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_lock(%s)", [LOCK_ID])
            try:
                adopt_association_tables(connection, self.stdout.write)
                super().handle(*args, **options)
            finally:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [LOCK_ID])
