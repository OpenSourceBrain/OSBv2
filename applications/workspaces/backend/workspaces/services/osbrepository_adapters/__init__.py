"""One adapter per repository type: what OSB does with that kind of repository.

An adapter's deployment-specific settings are ``adapters.<type>`` in the
workspaces values.yaml (``utils.adapter_config``), and the deployment's
credentials for it are declared in its ``secrets`` (``adapter_secrets``). An
adapter sends only the credential it is given as ``auth_token``, which the API
controllers choose (``workspaces/api/credentials.py``), and no credentials
without one.
"""

from typing import List

from workspaces.schema import ResourceOrigin

from .biomodelsadapter import BiomodelsAdapter
from .dandi import DandiAdapter
from .figshareadapter import FigShareAdapter
from .githubadapter import GitHubAdapter

# By repository type.
ADAPTERS = {
    "github": GitHubAdapter,
    "dandi": DandiAdapter,
    "figshare": FigShareAdapter,
    "biomodels": BiomodelsAdapter,
}

__all__ = [
    "ADAPTERS",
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
    osbrepository=None, repository_type=None, uri=None, *args, auth_token=None, **kwargs
):
    if osbrepository is not None:
        repository_type = osbrepository.repository_type
        uri = osbrepository.uri
    # The type may be an enum member coming from a schema object.
    repository_type = getattr(repository_type, "value", repository_type)
    adapter = ADAPTERS.get(repository_type)
    if adapter is None:
        return None
    return adapter(*args, osbrepository=osbrepository, uri=uri, auth_token=auth_token, **kwargs)


def adapter_for(osbrepository, auth_token=None):
    """Adapter for a stored repository, normalizing its uri as the legacy read did.

    The normalized uri is assigned back on the in-memory instance only; unlike
    SQLAlchemy's autoflush, Django never persists it without an explicit save.
    """
    adapter = get_repository_adapter(osbrepository=osbrepository, auth_token=auth_token)
    if adapter is not None:
        osbrepository.uri = adapter.get_base_uri()
    return adapter


def get_contexts(uri, repository_type, auth_token=None):
    adapter = get_repository_adapter(repository_type=repository_type, uri=uri, auth_token=auth_token)
    return adapter.get_contexts()


def get_resources(osbrepository, osbrepository_id=None, context=None, auth_token=None):
    adapter = get_repository_adapter(osbrepository=osbrepository, auth_token=auth_token)
    if not context:
        context = osbrepository.default_context
    return adapter.get_resources(context)


def get_description(osbrepository, context=None, auth_token=None):
    adapter = get_repository_adapter(osbrepository=osbrepository, auth_token=auth_token)
    if not context:
        context = osbrepository.default_context
    return adapter.get_description(context)


def get_tags(osbrepository, context=None, auth_token=None):
    adapter = get_repository_adapter(osbrepository=osbrepository, auth_token=auth_token)
    if not context:
        context = osbrepository.default_context
    return adapter.get_tags(context)


def create_copy_task(workspace_id, osbrepository_id, origins: List[ResourceOrigin]):
    from workspaces.models import OSBRepository

    osbrepository = OSBRepository.objects.filter(id=osbrepository_id).first()
    adapter = adapter_for(osbrepository)
    return adapter.create_copy_task(workspace_id=workspace_id, origins=origins)
