from django.contrib.admin.apps import AdminConfig


class WorkspacesAdminConfig(AdminConfig):
    """``django.contrib.admin``, with the workspaces admin site as ``admin.site``."""

    default_site = "workspaces.admin_site.WorkspacesAdminSite"
