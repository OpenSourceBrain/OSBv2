"""API schemas mirroring the component names of the legacy OpenAPI contract.

Class names are load-bearing: they become the OpenAPI component names, which in
turn become the model file names of the generated TypeScript client consumed by
osb-portal and backoffice.
"""

from datetime import datetime
from enum import Enum
from typing import List, Optional

from ninja import Schema
from pydantic import ConfigDict


class BaseSchema(Schema):
    """Base for every API schema.

    ``to_dict`` is what the cloudharness CDC event decorator calls when it
    publishes an object to Kafka.
    """

    def to_dict(self):
        return self.model_dump(mode="json")


class RepositoryType(str, Enum):
    dandi = "dandi"
    figshare = "figshare"
    github = "github"
    biomodels = "biomodels"


class RepositoryContentType(str, Enum):
    experimental = "experimental"
    modeling = "modeling"


class ResourceType(str, Enum):
    e = "e"
    m = "m"
    g = "g"
    u = "u"


class ResourceStatus(str, Enum):
    a = "a"
    e = "e"
    p = "p"


class Pagination(BaseSchema):
    current_page: Optional[int] = None
    number_of_pages: Optional[int] = None
    total: Optional[int] = None


class User(BaseSchema):
    id: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    username: Optional[str] = None
    email: Optional[str] = None


class Tag(BaseSchema):
    id: Optional[int] = None
    tag: Optional[str] = None


class VolumeStorage(BaseSchema):
    id: Optional[int] = None
    name: str


class WorkspaceCollaborator(BaseSchema):
    id: Optional[int] = None
    user_id: str


class WorkspaceImage(BaseSchema):
    id: Optional[int] = None
    image: str


class ResourceOrigin(BaseSchema):
    """Flattened union of RepositoryResource and DownloadResource.

    The legacy spec declared a discriminator-less ``oneOf``; every generated
    client merged both branches into one flat object, and origins round-trip
    verbatim between the repository tree and the import endpoint, so extra keys
    are preserved rather than dropped.
    """

    model_config = ConfigDict(extra="allow")

    name: Optional[str] = None
    path: Optional[str] = None
    osbrepository_id: Optional[int] = None
    size: Optional[int] = None
    timestamp_modified: Optional[datetime] = None
    ref: Optional[str] = None
    sha: Optional[str] = None


# The legacy spec modelled per-provider resource variants that all carry the
# same flattened shape; the adapters build these.
RepositoryResource = ResourceOrigin
GITRepositoryResource = ResourceOrigin
DandiRepositoryResource = ResourceOrigin
FigshareRepositoryResource = ResourceOrigin
BiomodelsRepositoryResource = ResourceOrigin
DownloadResource = ResourceOrigin


class RepositoryResourceNode(BaseSchema):
    resource: Optional[ResourceOrigin] = None
    children: Optional[List["RepositoryResourceNode"]] = None


RepositoryResourceNode.model_rebuild()


class RepositoryInfo(BaseSchema):
    contexts: Optional[List[str]] = None
    name: Optional[str] = None
    summary: Optional[str] = None
    tags: Optional[List[str]] = None


class WorkspaceResource(BaseSchema):
    id: Optional[int] = None
    name: str
    status: Optional[ResourceStatus] = ResourceStatus.p
    timestamp_created: Optional[datetime] = None
    timestamp_updated: Optional[datetime] = None
    timestamp_last_opened: Optional[datetime] = None
    # Required by the contract, and the generated clients dereference it
    # unguarded on every resource they read.
    resource_type: ResourceType
    workspace_id: Optional[int] = None
    origin: Optional[ResourceOrigin] = None
    path: Optional[str] = None


class Workspace(BaseSchema):
    id: Optional[int] = None
    name: str
    description: str
    timestamp_created: Optional[datetime] = None
    timestamp_updated: Optional[datetime] = None
    last_opened_resource_id: Optional[int] = None
    thumbnail: Optional[str] = None
    gallery: Optional[List[WorkspaceImage]] = None
    user_id: Optional[str] = None
    publicable: bool = False
    featured: bool = False
    license: Optional[str] = None
    collaborators: Optional[List[WorkspaceCollaborator]] = None
    storage: Optional[VolumeStorage] = None
    tags: Optional[List[Tag]] = None
    resources: Optional[List[WorkspaceResource]] = None
    user: Optional[User] = None


class OSBRepository(BaseSchema):
    id: Optional[int] = None
    name: str
    summary: Optional[str] = None
    repository_type: RepositoryType
    content_types: str
    auto_sync: bool = True
    uri: str
    default_context: Optional[str] = None
    thumbnail: Optional[str] = None
    user_id: Optional[str] = None
    timestamp_created: Optional[datetime] = None
    timestamp_updated: Optional[datetime] = None
    tags: Optional[List[Tag]] = None
    context_resources: Optional[RepositoryResourceNode] = None
    contexts: Optional[List[str]] = None
    user: Optional[User] = None
    content_types_list: Optional[List[RepositoryContentType]] = None
    description: Optional[str] = None
    timestamp_modified: Optional[datetime] = None


# ---------------------------------------------------------------------------
# List envelopes. The names match the components the legacy generator emitted,
# keeping the generated client model file names stable.
# ---------------------------------------------------------------------------


class InlineResponse200(BaseSchema):
    pagination: Optional[Pagination] = None
    workspaces: Optional[List[Workspace]] = None


class InlineResponse2001(BaseSchema):
    pagination: Optional[Pagination] = None
    osbrepositories: Optional[List[OSBRepository]] = None


class InlineResponse2002(BaseSchema):
    pagination: Optional[Pagination] = None
    volumestorages: Optional[List[VolumeStorage]] = None


class InlineResponse2003(BaseSchema):
    pagination: Optional[Pagination] = None
    tags: Optional[List[Tag]] = None


class InlineObject(BaseSchema):
    """Body of ``POST /workspace/{id}/import``."""

    resourceorigins: Optional[List[ResourceOrigin]] = None


# Readable aliases for internal use.
WorkspacesEnvelope = InlineResponse200
OSBRepositoriesEnvelope = InlineResponse2001
VolumeStoragesEnvelope = InlineResponse2002
TagsEnvelope = InlineResponse2003
