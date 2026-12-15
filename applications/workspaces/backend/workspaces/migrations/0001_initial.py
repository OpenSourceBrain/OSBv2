"""Initial schema, matching the tables OpenAlchemy created for the Flask app.

An existing deployment adopts its data with ``locked_migrate --fake-initial``:
every table already exists under these names, so this migration is recorded
without running any DDL. ``--fake-initial`` only checks that the tables exist,
so ``locked_migrate`` first adds the one thing they lack, the ``id`` of the tag
association tables (``workspaces.legacy_schema``); plain ``migrate`` would not.
"""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("django_baseapp", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="OSBRepository",
            fields=[
                ("id", models.AutoField(primary_key=True, serialize=False)),
                ("name", models.TextField()),
                ("summary", models.TextField(blank=True, null=True)),
                ("repository_type", models.TextField()),
                ("content_types", models.TextField()),
                ("auto_sync", models.BooleanField(default=True)),
                ("uri", models.TextField()),
                ("default_context", models.TextField(blank=True, null=True)),
                ("thumbnail", models.TextField(blank=True, null=True)),
                ("user_id", models.TextField(blank=True, null=True)),
                ("timestamp_created", models.DateTimeField(blank=True, null=True)),
                ("timestamp_updated", models.DateTimeField(blank=True, null=True)),
            ],
            options={
                "db_table": "osbrepository",
            },
        ),
        migrations.CreateModel(
            name="Tag",
            fields=[
                ("id", models.AutoField(primary_key=True, serialize=False)),
                ("tag", models.TextField(blank=True, null=True, unique=True)),
            ],
            options={
                "db_table": "tag",
            },
        ),
        migrations.CreateModel(
            name="VolumeStorage",
            fields=[
                ("id", models.AutoField(primary_key=True, serialize=False)),
                ("name", models.TextField()),
            ],
            options={
                "db_table": "volumestorage",
            },
        ),
        migrations.CreateModel(
            name="OSBRepositoryTag",
            fields=[
                ("id", models.AutoField(primary_key=True, serialize=False)),
                (
                    "osbrepository",
                    models.ForeignKey(
                        db_column="osbrepository_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        to="workspaces.osbrepository",
                    ),
                ),
                (
                    "tag",
                    models.ForeignKey(
                        db_column="tag_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        to="workspaces.tag",
                    ),
                ),
            ],
            options={
                "db_table": "osbrepository_tag",
                "unique_together": {("osbrepository", "tag")},
            },
        ),
        migrations.AddField(
            model_name="osbrepository",
            name="tags",
            field=models.ManyToManyField(
                related_name="osbrepositories",
                through="workspaces.OSBRepositoryTag",
                to="workspaces.tag",
            ),
        ),
        migrations.CreateModel(
            name="Workspace",
            fields=[
                ("id", models.AutoField(primary_key=True, serialize=False)),
                ("name", models.TextField()),
                ("description", models.TextField()),
                ("timestamp_created", models.DateTimeField(blank=True, null=True)),
                ("timestamp_updated", models.DateTimeField(blank=True, null=True)),
                ("last_opened_resource_id", models.IntegerField(blank=True, null=True)),
                ("thumbnail", models.TextField(blank=True, null=True)),
                ("user_id", models.TextField(blank=True, null=True)),
                ("publicable", models.BooleanField(default=False)),
                ("featured", models.BooleanField(default=False)),
                ("license", models.TextField(blank=True, null=True)),
                (
                    "storage",
                    models.ForeignKey(
                        blank=True,
                        db_column="volumestorage_id",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="workspaces",
                        to="workspaces.volumestorage",
                    ),
                ),
            ],
            options={
                "db_table": "workspace",
            },
        ),
        migrations.CreateModel(
            name="WorkspaceCollaborator",
            fields=[
                ("id", models.AutoField(primary_key=True, serialize=False)),
                ("user_id", models.TextField()),
                (
                    "workspace",
                    models.ForeignKey(
                        blank=True,
                        db_column="workspace_id",
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="collaborators",
                        to="workspaces.workspace",
                    ),
                ),
            ],
            options={
                "db_table": "workspacecollaborator",
            },
        ),
        migrations.CreateModel(
            name="WorkspaceImage",
            fields=[
                ("id", models.AutoField(primary_key=True, serialize=False)),
                ("image", models.TextField()),
                (
                    "workspace",
                    models.ForeignKey(
                        blank=True,
                        db_column="workspace_id",
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="gallery",
                        to="workspaces.workspace",
                    ),
                ),
            ],
            options={
                "db_table": "workspaceimage",
            },
        ),
        migrations.CreateModel(
            name="WorkspaceResource",
            fields=[
                ("id", models.AutoField(primary_key=True, serialize=False)),
                ("name", models.TextField()),
                ("status", models.TextField(default="p")),
                ("timestamp_created", models.DateTimeField(blank=True, null=True)),
                ("timestamp_updated", models.DateTimeField(blank=True, null=True)),
                ("timestamp_last_opened", models.DateTimeField(blank=True, null=True)),
                ("resource_type", models.TextField(default="g")),
                ("origin", models.TextField(blank=True, null=True)),
                ("folder", models.TextField(blank=True, null=True)),
                (
                    "workspace",
                    models.ForeignKey(
                        blank=True,
                        db_column="workspace_id",
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="resources",
                        to="workspaces.workspace",
                    ),
                ),
            ],
            options={
                "db_table": "Workspaceresource",
            },
        ),
        migrations.CreateModel(
            name="WorkspaceTag",
            fields=[
                ("id", models.AutoField(primary_key=True, serialize=False)),
                (
                    "tag",
                    models.ForeignKey(
                        db_column="tag_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        to="workspaces.tag",
                    ),
                ),
                (
                    "workspace",
                    models.ForeignKey(
                        db_column="workspace_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        to="workspaces.workspace",
                    ),
                ),
            ],
            options={
                "db_table": "workspace_tag",
                "unique_together": {("workspace", "tag")},
            },
        ),
        migrations.AddField(
            model_name="workspace",
            name="tags",
            field=models.ManyToManyField(
                related_name="workspaces",
                through="workspaces.WorkspaceTag",
                to="workspaces.tag",
            ),
        ),
    ]
