"""Django models mapped onto the legacy OpenAlchemy-generated schema.

The tables were created by OpenAlchemy from the OpenAPI spec of the Flask
application, so every model pins ``db_table`` and every relation pins
``db_column`` to the name the old schema used. Columns are unbounded ``text``
and timestamps are naive (``USE_TZ = False``), matching what the old app wrote.
"""

from django.db import models


class Tag(models.Model):
    id = models.AutoField(primary_key=True)
    tag = models.TextField(null=True, blank=True, unique=True)

    class Meta:
        db_table = "tag"

    def __str__(self):
        return self.tag or ""


class VolumeStorage(models.Model):
    id = models.AutoField(primary_key=True)
    name = models.TextField()

    class Meta:
        db_table = "volumestorage"

    def __str__(self):
        return self.name


class Workspace(models.Model):
    id = models.AutoField(primary_key=True)
    name = models.TextField()
    description = models.TextField()
    timestamp_created = models.DateTimeField(null=True, blank=True)
    timestamp_updated = models.DateTimeField(null=True, blank=True)
    # Plain integer, not a foreign key: the legacy schema has no constraint here
    # and rows may point at a resource that has since been deleted.
    last_opened_resource_id = models.IntegerField(null=True, blank=True)
    thumbnail = models.TextField(null=True, blank=True)
    user_id = models.TextField(null=True, blank=True)
    publicable = models.BooleanField(default=False)
    featured = models.BooleanField(default=False)
    license = models.TextField(null=True, blank=True)
    # OpenAlchemy named the column after the referenced table, not the property.
    storage = models.ForeignKey(
        VolumeStorage,
        null=True,
        blank=True,
        db_column="volumestorage_id",
        on_delete=models.SET_NULL,
        related_name="workspaces",
    )
    tags = models.ManyToManyField(Tag, through="WorkspaceTag", related_name="workspaces")

    class Meta:
        db_table = "workspace"

    def __str__(self):
        return f"{self.id}: {self.name}"


class WorkspaceTag(models.Model):
    id = models.AutoField(primary_key=True)
    workspace = models.ForeignKey(
        Workspace, db_column="workspace_id", on_delete=models.CASCADE
    )
    tag = models.ForeignKey(Tag, db_column="tag_id", on_delete=models.CASCADE)

    class Meta:
        db_table = "workspace_tag"
        unique_together = ("workspace", "tag")


class WorkspaceCollaborator(models.Model):
    id = models.AutoField(primary_key=True)
    user_id = models.TextField()
    workspace = models.ForeignKey(
        Workspace,
        null=True,
        blank=True,
        db_column="workspace_id",
        on_delete=models.CASCADE,
        related_name="collaborators",
    )

    class Meta:
        db_table = "workspacecollaborator"


class WorkspaceImage(models.Model):
    id = models.AutoField(primary_key=True)
    image = models.TextField()
    workspace = models.ForeignKey(
        Workspace,
        null=True,
        blank=True,
        db_column="workspace_id",
        on_delete=models.CASCADE,
        related_name="gallery",
    )

    class Meta:
        db_table = "workspaceimage"


class WorkspaceResource(models.Model):
    id = models.AutoField(primary_key=True)
    name = models.TextField()
    status = models.TextField(default="p")
    timestamp_created = models.DateTimeField(null=True, blank=True)
    timestamp_updated = models.DateTimeField(null=True, blank=True)
    timestamp_last_opened = models.DateTimeField(null=True, blank=True)
    resource_type = models.TextField(default="g")
    # JSON serialized as text, as written by the Flask app.
    origin = models.TextField(null=True, blank=True)
    workspace = models.ForeignKey(
        Workspace,
        null=True,
        blank=True,
        db_column="workspace_id",
        on_delete=models.CASCADE,
        related_name="resources",
    )
    # The API calls this field `path`; `folder` is the legacy column name.
    folder = models.TextField(null=True, blank=True)

    class Meta:
        db_table = "Workspaceresource"

    def __str__(self):
        return f"{self.id}: {self.name}"


class OSBRepository(models.Model):
    id = models.AutoField(primary_key=True)
    name = models.TextField()
    summary = models.TextField(null=True, blank=True)
    repository_type = models.TextField()
    content_types = models.TextField()
    auto_sync = models.BooleanField(default=True)
    uri = models.TextField()
    default_context = models.TextField(null=True, blank=True)
    thumbnail = models.TextField(null=True, blank=True)
    user_id = models.TextField(null=True, blank=True)
    timestamp_created = models.DateTimeField(null=True, blank=True)
    timestamp_updated = models.DateTimeField(null=True, blank=True)
    tags = models.ManyToManyField(
        Tag, through="OSBRepositoryTag", related_name="osbrepositories"
    )

    class Meta:
        db_table = "osbrepository"

    def __str__(self):
        return f"{self.id}: {self.name}"


class OSBRepositoryTag(models.Model):
    id = models.AutoField(primary_key=True)
    osbrepository = models.ForeignKey(
        OSBRepository, db_column="osbrepository_id", on_delete=models.CASCADE
    )
    tag = models.ForeignKey(Tag, db_column="tag_id", on_delete=models.CASCADE)

    class Meta:
        db_table = "osbrepository_tag"
        unique_together = ("osbrepository", "tag")
