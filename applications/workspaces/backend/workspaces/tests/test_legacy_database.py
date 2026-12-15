"""The rollout's migration step against the database the Flask application created.

The application keeps the database of the Flask/OpenAlchemy implementation (see
``workspaces.legacy_schema``). The suite's own database is built by ``migrate``,
so it never has that shape: these tests rebuild the workspaces tables from the
schema captured on osb2dev (``resources/legacy_schema.sql``), run the command of
the ``run-migrations`` init container, and use the API on the result.

On 2026-12-14 osb2dev answered 500 to every request that loaded tags (``column
workspace_tag.id does not exist``): the init container recorded the initial
migration with ``--fake-initial``, but nothing had adopted the association
tables, so the pod started on a schema the models could not query.

The legacy schema and its adoption are PostgreSQL DDL, so most of these tests
need PostgreSQL::

    CH_CURRENT_APP_NAME=workspaces CH_VALUES_PATH=<allvalues whose workspaces
    database is a reachable postgres> python manage.py test workspaces
"""

import os
from io import StringIO
from unittest import mock, skipUnless

import yaml
from django.apps import apps
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.db.migrations.recorder import MigrationRecorder
from django.test import SimpleTestCase, TestCase

from workspaces import models
from workspaces.legacy_schema import ASSOCIATION_TABLES, adopt_association_tables
from workspaces.tests.utils import ApiTestCase, make_user

RESOURCES = os.path.join(os.path.dirname(__file__), "resources")
LEGACY_SCHEMA = os.path.join(RESOURCES, "legacy_schema.sql")
# Present in a checkout, not in the image (which only holds the backend).
DEPLOY_VALUES = os.path.join(
    os.path.dirname(__file__), "..", "..", "..", "deploy", "values.yaml"
)

#: The command of the run-migrations init container in deploy/values.yaml.
INIT_CONTAINER_COMMAND = ["python", "manage.py", "locked_migrate", "--fake-initial"]

OWNER = "owner-kc-id"
OTHER = "other-kc-id"

on_postgres = skipUnless(
    connection.vendor == "postgresql", "the legacy schema is PostgreSQL DDL"
)


def run_init_container():
    """Run what the run-migrations init container runs; return its output."""
    out = StringIO()
    name, *args = INIT_CONTAINER_COMMAND[2:]
    call_command(name, *args, verbosity=0, stdout=out)
    return out.getvalue()


def workspaces_tables():
    return [m._meta.db_table for m in apps.get_app_config("workspaces").get_models()]


def drop_workspaces_tables(cursor):
    """Remove what ``migrate`` built for the app, so it can be rebuilt differently."""
    tables = ", ".join(f'"{t}"' for t in workspaces_tables())
    cursor.execute(f"DROP TABLE {tables} CASCADE")
    cursor.execute("DELETE FROM django_migrations WHERE app = 'workspaces'")


def columns(table):
    with connection.cursor() as cursor:
        return {c.name for c in connection.introspection.get_table_description(cursor, table)}


def constraints(table):
    with connection.cursor() as cursor:
        return connection.introspection.get_constraints(cursor, table)


def initial_migration_recorded():
    return MigrationRecorder.Migration.objects.filter(
        app="workspaces", name="0001_initial"
    ).exists()


def link_pairs(table):
    owner_column, tag_column = ASSOCIATION_TABLES[table]
    with connection.cursor() as cursor:
        cursor.execute(f'SELECT {owner_column}, {tag_column} FROM "{table}" ORDER BY 1, 2')
        return cursor.fetchall()


class InitContainerCommandTest(SimpleTestCase):
    """Runs anywhere: ties these tests to what the deployment actually runs."""

    @skipUnless(os.path.exists(DEPLOY_VALUES), "deploy/values.yaml is not in the image")
    def test_the_init_container_runs_the_command_these_tests_cover(self):
        with open(DEPLOY_VALUES) as handle:
            values = yaml.safe_load(handle)
        container = values["harness"]["deployment"]["extraContainers"]["run-migrations"]
        self.assertTrue(container["initContainer"])
        self.assertEqual(container["command"], INIT_CONTAINER_COMMAND)


class LockedMigrateOrderTest(SimpleTestCase):
    """What ``locked_migrate`` does on PostgreSQL, checked without one.

    The PostgreSQL tests below are skipped where the suite runs on SQLite (as in
    CI's unit step), and there ``locked_migrate`` never reaches the adoption, so
    this is what catches the adoption being dropped from the rollout.
    """

    def setUp(self):
        self.calls = []
        pg = mock.MagicMock(vendor="postgresql")
        cursor = pg.cursor.return_value.__enter__.return_value
        cursor.execute.side_effect = self.record_sql
        command = "workspaces.management.commands.locked_migrate"
        self.adopt = self.patch(f"{command}.adopt_association_tables", "adopt")
        self.migrate = self.patch(
            "django.core.management.commands.migrate.Command.handle", "migrate"
        )
        patcher = mock.patch(f"{command}.connections", {"default": pg})
        patcher.start()
        self.addCleanup(patcher.stop)

    def record_sql(self, sql, params=None):
        self.calls.append(sql.split("(")[0])

    def patch(self, target, name):
        patcher = mock.patch(target, side_effect=lambda *a, **k: self.calls.append(name))
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_the_legacy_tables_are_adopted_under_the_lock_before_migrating(self):
        run_init_container()
        self.assertEqual(
            self.calls,
            ["SELECT pg_advisory_lock", "adopt", "migrate", "SELECT pg_advisory_unlock"],
        )

    def test_a_failed_adoption_does_not_migrate_and_releases_the_lock(self):
        self.adopt.side_effect = CommandError("duplicates")
        with self.assertRaises(CommandError):
            run_init_container()
        self.migrate.assert_not_called()
        self.assertEqual(self.calls, ["SELECT pg_advisory_lock", "SELECT pg_advisory_unlock"])


class InitContainerOnAnyDatabaseTest(TestCase):
    def test_an_up_to_date_database_is_left_alone(self):
        # Also what a local sqlite setup runs: no advisory lock, nothing to adopt.
        output = run_init_container()
        self.assertNotIn("surrogate key", output)
        self.assertTrue(initial_migration_recorded())

    def test_adopt_legacy_db_without_migrate_reports_nothing_to_do(self):
        out = StringIO()
        call_command("adopt_legacy_db", "--no-migrate", stdout=out)
        self.assertIn("nothing to", out.getvalue())


@on_postgres
class FreshDatabaseTest(TestCase):
    def test_a_new_deployment_is_simply_migrated(self):
        with connection.cursor() as cursor:
            drop_workspaces_tables(cursor)

        output = run_init_container()

        self.assertNotIn("surrogate key", output)
        self.assertTrue(initial_migration_recorded())
        for table in ASSOCIATION_TABLES:
            self.assertIn("id", columns(table))
        # Nothing for the adoption to do afterwards either.
        self.assertEqual(adopt_association_tables(connection), [])


@on_postgres
class LegacyDatabaseTest(ApiTestCase):
    """osb2dev's tables (no primary key on the association tables), then a rollout."""

    #: OpenAlchemy may also have given the association tables a composite key.
    composite_primary_key = False

    def setUp(self):
        super().setUp()
        self.owner = make_user(OWNER)
        self.other = make_user(OTHER)
        with connection.cursor() as cursor:
            drop_workspaces_tables(cursor)
            with open(LEGACY_SCHEMA) as handle:
                cursor.execute(handle.read())
            if self.composite_primary_key:
                for table, pair in ASSOCIATION_TABLES.items():
                    cursor.execute(
                        f'ALTER TABLE "{table}" ADD PRIMARY KEY ({", ".join(pair)})'
                    )
            self._insert_legacy_rows(cursor)

    def _insert_legacy_rows(self, cursor):
        """Rows as the Flask application wrote them."""
        cursor.execute("INSERT INTO tag (tag) VALUES ('NeuroML'), ('SBML'), ('unused')")
        cursor.execute(
            "INSERT INTO workspace (name, description, user_id, publicable, featured,"
            " timestamp_created, timestamp_updated) VALUES"
            " ('Private one', 'd', %s, false, false, now(), now()),"
            " ('Public one', 'd', %s, true, true, now(), now())",
            [OWNER, OWNER],
        )
        cursor.execute(
            "INSERT INTO osbrepository (name, repository_type, content_types, auto_sync, uri,"
            " user_id) VALUES ('Repo one', 'github', 'modeling', true,"
            " 'https://github.com/OpenSourceBrain/OSBv2', %s)",
            [OWNER],
        )
        cursor.execute(
            "INSERT INTO workspace_tag (workspace_id, tag_id)"
            " SELECT w.id, t.id FROM workspace w, tag t"
            " WHERE (w.name, t.tag) IN (('Private one', 'NeuroML'), ('Private one', 'SBML'),"
            " ('Public one', 'NeuroML'))"
        )
        cursor.execute(
            "INSERT INTO osbrepository_tag (osbrepository_id, tag_id)"
            " SELECT r.id, t.id FROM osbrepository r, tag t WHERE t.tag = 'SBML'"
        )

    def workspace(self, name):
        return models.Workspace.objects.get(name=name)

    def tag_names(self, item):
        return sorted(t["tag"] for t in item["tags"])

    # -- the schema --------------------------------------------------------

    def test_the_legacy_association_tables_have_no_surrogate_key(self):
        # Guards the fixture: this is the shape that broke osb2dev.
        for table in ASSOCIATION_TABLES:
            self.assertNotIn("id", columns(table))

    def test_the_rollout_gives_the_association_tables_a_surrogate_key(self):
        output = run_init_container()

        self.assertTrue(initial_migration_recorded())
        for table, pair in ASSOCIATION_TABLES.items():
            self.assertIn(f"{table}: adopted.", output)
            found = constraints(table).values()
            self.assertIn(["id"], [c["columns"] for c in found if c["primary_key"]])
            unique = [c["columns"] for c in found if c["unique"] and not c["primary_key"]]
            self.assertIn(list(pair), unique)

    def test_a_database_already_recorded_as_migrated_is_still_adopted(self):
        # osb2dev's state: an earlier rollout had recorded the initial migration
        # with --fake-initial, without adopting the association tables.
        MigrationRecorder(connection).record_applied("workspaces", "0001_initial")

        output = run_init_container()

        self.assertIn("workspace_tag: adopted.", output)
        self.assertIn("osbrepository_tag: adopted.", output)
        response = self.get(
            "/workspace", user=self.owner, page=1, per_page=24, q="", tags=""
        )
        self.assertEqual(response.status_code, 200)

    def test_every_model_column_exists_after_the_rollout(self):
        run_init_container()
        for model in apps.get_app_config("workspaces").get_models():
            table = model._meta.db_table
            existing = columns(table)
            for field in model._meta.concrete_fields:
                with self.subTest(table=table, column=field.column):
                    self.assertIn(field.column, existing)

    def test_the_rollout_keeps_every_link(self):
        before = {table: link_pairs(table) for table in ASSOCIATION_TABLES}
        run_init_container()
        self.assertEqual({table: link_pairs(table) for table in ASSOCIATION_TABLES}, before)

    def test_running_the_rollout_again_changes_nothing(self):
        run_init_container()
        before = {table: constraints(table) for table in ASSOCIATION_TABLES}

        output = run_init_container()

        self.assertNotIn("surrogate key", output)
        self.assertEqual({table: constraints(table) for table in ASSOCIATION_TABLES}, before)

    def test_a_link_stored_twice_stops_the_rollout_before_that_table_changes(self):
        # Without a primary key nothing stopped the Flask app from storing a link
        # twice; the unique constraint the models declare cannot be added then.
        # Each table is adopted on its own, so the first one gets through.
        with connection.cursor() as cursor:
            if self.composite_primary_key:
                cursor.execute(
                    "ALTER TABLE osbrepository_tag DROP CONSTRAINT osbrepository_tag_pkey"
                )
            cursor.execute(
                "INSERT INTO osbrepository_tag SELECT * FROM osbrepository_tag LIMIT 1"
            )
        links = link_pairs("osbrepository_tag")

        with self.assertRaisesMessage(
            CommandError, "osbrepository_tag: 1 (osbrepository_id, tag_id) pair(s)"
        ):
            run_init_container()

        self.assertIn("id", columns("workspace_tag"))
        self.assertNotIn("id", columns("osbrepository_tag"))
        self.assertEqual(link_pairs("osbrepository_tag"), links)
        # The pod does not start on a half-adopted database.
        self.assertFalse(initial_migration_recorded())

        # Once the copy is removed, the next rollout finishes the job.
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM osbrepository_tag"
                " WHERE ctid = (SELECT max(ctid) FROM osbrepository_tag)"
            )
        output = run_init_container()
        self.assertNotIn("workspace_tag: adopted.", output)
        self.assertIn("osbrepository_tag: adopted.", output)
        self.assertTrue(initial_migration_recorded())

    def test_adopt_legacy_db_by_hand_adopts_and_records_the_initial_migration(self):
        out = StringIO()
        call_command("adopt_legacy_db", verbosity=0, stdout=out)
        self.assertIn("workspace_tag: adopted.", out.getvalue())
        self.assertTrue(initial_migration_recorded())

    def test_adopt_legacy_db_no_migrate_adopts_only(self):
        call_command("adopt_legacy_db", "--no-migrate", stdout=StringIO())
        self.assertIn("id", columns("workspace_tag"))
        self.assertFalse(initial_migration_recorded())

    # -- the API on the adopted database ----------------------------------
    # What osb2dev answered 500 to, on a database it had adopted itself.

    def test_the_owner_lists_their_workspaces_with_their_tags(self):
        run_init_container()
        # The portal's request for the logged-in workspace list.
        response = self.get(
            "/workspace", user=self.owner, page=1, per_page=24, q="", tags=""
        )
        self.assertEqual(response.status_code, 200)
        tags = {w["name"]: self.tag_names(w) for w in response.json()["workspaces"]}
        self.assertEqual(tags, {"Private one": ["NeuroML", "SBML"], "Public one": ["NeuroML"]})

    def test_the_public_listings_show_tags(self):
        run_init_container()
        featured = self.get("/workspace", q="publicable=true+featured=true")
        self.assertEqual(featured.status_code, 200)
        self.assertEqual(
            [self.tag_names(w) for w in featured.json()["workspaces"]], [["NeuroML"]]
        )

        repositories = self.get("/osbrepository")
        self.assertEqual(repositories.status_code, 200)
        self.assertEqual(
            [self.tag_names(r) for r in repositories.json()["osbrepositories"]], [["SBML"]]
        )

    def test_a_workspace_is_read_with_its_tags(self):
        run_init_container()
        response = self.get(f"/workspace/{self.workspace('Private one').id}", user=self.owner)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.tag_names(response.json()), ["NeuroML", "SBML"])

    def test_tags_are_replaced_on_update(self):
        run_init_container()
        workspace = self.workspace("Private one")
        response = self.put(
            f"/workspace/{workspace.id}",
            json={
                "name": "Private one",
                "description": "d",
                "tags": [{"tag": "SBML"}, {"tag": "new"}],
            },
            user=self.owner,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.tag_names(response.json()), ["SBML", "new"])
        # New links take their key from the sequence the adoption created.
        self.assertTrue(all(link.id for link in workspace.workspacetag_set.all()))

    def test_a_repository_is_created_with_tags(self):
        run_init_container()
        response = self.post(
            "/osbrepository",
            json={
                "name": "Repo two",
                "repository_type": "github",
                "content_types": "modeling",
                "uri": "https://github.com/OpenSourceBrain/other",
                "tags": [{"tag": "NeuroML"}],
            },
            user=self.owner,
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(self.tag_names(response.json()), ["NeuroML"])

    def test_a_workspace_is_cloned_with_its_tags(self):
        run_init_container()
        source = self.workspace("Public one")
        response = self.put(f"/workspace/{source.id}/clone", user=self.other)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.tag_names(response.json()), ["NeuroML"])

    def test_deleting_a_workspace_removes_its_links(self):
        run_init_container()
        workspace = self.workspace("Private one")
        response = self.delete(f"/workspace/{workspace.id}", user=self.owner)
        self.assertEqual(response.status_code, 204)
        self.assertNotIn(workspace.id, [w for w, _ in link_pairs("workspace_tag")])
        self.assertEqual(models.Tag.objects.filter(tag="SBML").count(), 1)


class LegacyDatabaseWithCompositeKeyTest(LegacyDatabaseTest):
    """The same, had OpenAlchemy keyed the association tables on (owner, tag)."""

    composite_primary_key = True
