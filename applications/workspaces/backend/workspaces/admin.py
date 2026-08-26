from django.contrib import admin

from workspaces import models


@admin.register(models.Workspace)
class WorkspaceAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "user_id", "publicable", "featured", "timestamp_updated")
    list_filter = ("publicable", "featured")
    search_fields = ("name", "description", "user_id")
    ordering = ("-timestamp_updated",)


@admin.register(models.WorkspaceResource)
class WorkspaceResourceAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "workspace", "status", "resource_type", "folder")
    list_filter = ("status", "resource_type")
    search_fields = ("name", "folder")


@admin.register(models.OSBRepository)
class OSBRepositoryAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "repository_type", "content_types", "user_id", "uri")
    list_filter = ("repository_type",)
    search_fields = ("name", "summary", "uri", "user_id")


@admin.register(models.Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ("id", "tag")
    search_fields = ("tag",)


@admin.register(models.VolumeStorage)
class VolumeStorageAdmin(admin.ModelAdmin):
    list_display = ("id", "name")


admin.site.register(models.WorkspaceImage)
admin.site.register(models.WorkspaceCollaborator)
