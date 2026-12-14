from django.db.models import Count

from workspaces import models


def get_user_resource_counts() -> dict:
    """Per-user totals of workspaces and repositories, keyed by Keycloak user id.

    Counts include private resources, so callers must be administrators (the
    endpoint enforces it). Users without any resources have no entry.
    """
    counts = {}
    for model, key in ((models.Workspace, "workspaces"), (models.OSBRepository, "repositories")):
        rows = model.objects.exclude(user_id__isnull=True).exclude(user_id="").values("user_id")
        for row in rows.annotate(num=Count("id")).order_by():
            counts.setdefault(row["user_id"], {"workspaces": 0, "repositories": 0})[key] = row["num"]
    return counts
