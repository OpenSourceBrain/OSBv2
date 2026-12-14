from typing import List

from workspaces.schema import ResourceOrigin

from .biomodelsadapter import BiomodelsAdapter
from .dandiadapter import DandiAdapter
from .figshareadapter import FigShareAdapter
from .githubadapter import GitHubAdapter

__all__ = [
    "BiomodelsAdapter",
    "DandiAdapter",
    "FigShareAdapter",
    "GitHubAdapter",
    "get_repository_adapter",
    "get_contexts",
    "get_resources",
    "get_description",
    "get_tags",
    "create_copy_task",
]


def get_repository_adapter(
    osbrepository=None, repository_type=None, uri=None, *args, **kwargs
):
    if osbrepository is not None:
        repository_type = osbrepository.repository_type
        uri = osbrepository.uri
    # The type may be an enum member coming from a schema object.
    repository_type = getattr(repository_type, "value", repository_type)
    if repository_type == "github":
        return GitHubAdapter(*args, osbrepository=osbrepository, uri=uri, **kwargs)
    elif repository_type == "dandi":
        return DandiAdapter(*args, osbrepository=osbrepository, uri=uri, **kwargs)
    elif repository_type == "figshare":
        return FigShareAdapter(*args, osbrepository=osbrepository, uri=uri, **kwargs)
    elif repository_type == "biomodels":
        return BiomodelsAdapter(*args, osbrepository=osbrepository, uri=uri, **kwargs)
    return None


def adapter_for(osbrepository):
    """Adapter for a stored repository, normalizing its uri as the legacy read did.

    The normalized uri is assigned back on the in-memory instance only; unlike
    SQLAlchemy's autoflush, Django never persists it without an explicit save.
    """
    adapter = get_repository_adapter(osbrepository=osbrepository)
    if adapter is not None:
        osbrepository.uri = adapter.get_base_uri()
    return adapter


def get_contexts(uri, repository_type):
    adapter = get_repository_adapter(repository_type=repository_type, uri=uri)
    return adapter.get_contexts()


def get_resources(osbrepository, osbrepository_id=None, context=None):
    adapter = get_repository_adapter(osbrepository=osbrepository)
    if not context:
        context = osbrepository.default_context
    return adapter.get_resources(context)


def get_description(osbrepository, context=None):
    adapter = get_repository_adapter(osbrepository=osbrepository)
    if not context:
        context = osbrepository.default_context
    return adapter.get_description(context)


def get_tags(osbrepository, context=None):
    adapter = get_repository_adapter(osbrepository=osbrepository)
    if not context:
        context = osbrepository.default_context
    return adapter.get_tags(context)


def create_copy_task(workspace_id, osbrepository_id, origins: List[ResourceOrigin]):
    from workspaces.models import OSBRepository

    osbrepository = OSBRepository.objects.filter(id=osbrepository_id).first()
    adapter = adapter_for(osbrepository)
    return adapter.create_copy_task(workspace_id=workspace_id, origins=origins)
