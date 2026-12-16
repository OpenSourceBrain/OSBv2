"""API schemas mirroring the component names of the legacy OpenAPI contract.

Class names are load-bearing: they become the OpenAPI component names, which in
turn become the model file names of the generated TypeScript client consumed by
osb-portal and backoffice.
"""

from datetime import datetime, timezone
from enum import Enum
from typing import Annotated, Dict, List, Optional

from ninja import Schema
from pydantic import ConfigDict, Field, PlainSerializer, WithJsonSchema


def _utc_isoformat(value: datetime) -> str:
    """Render a timestamp the way the Flask application did.

    The database holds naive UTC timestamps and connexion's encoder appended a
    ``Z`` to them. Without it, JavaScript (the portal's generated client does
    ``new Date(value)``) reads an offset-less ISO string as *local* time.
    """
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value.isoformat() + "Z"


# A timestamp as published: naive UTC in the database, ``...Z`` on the wire. The
# schema is pinned so the contract keeps `format: date-time`, which is what makes
# the generated clients parse these fields into dates.
Timestamp = Annotated[
    datetime,
    # "always": ninja dumps responses in python mode and leaves datetimes to
    # Django's JSON encoder, which would truncate them to milliseconds, no "Z".
    PlainSerializer(_utc_isoformat, return_type=str, when_used="always"),
    WithJsonSchema({"type": "string", "format": "date-time"}),
]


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
    timestamp_modified: Optional[Timestamp] = None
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
    timestamp_created: Optional[Timestamp] = None
    timestamp_updated: Optional[Timestamp] = None
    timestamp_last_opened: Optional[Timestamp] = None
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
    timestamp_created: Optional[Timestamp] = None
    timestamp_updated: Optional[Timestamp] = None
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
    timestamp_created: Optional[Timestamp] = None
    timestamp_updated: Optional[Timestamp] = None
    tags: Optional[List[Tag]] = None
    context_resources: Optional[RepositoryResourceNode] = None
    contexts: Optional[List[str]] = None
    user: Optional[User] = None
    content_types_list: Optional[List[RepositoryContentType]] = None
    description: Optional[str] = None
    timestamp_modified: Optional[Timestamp] = None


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


class UserResourceCount(BaseSchema):
    workspaces: Optional[int] = None
    repositories: Optional[int] = None


# Body of ``GET /user-resource-counts``: per-user counts keyed by Keycloak id.
UserResourceCounts = Dict[str, UserResourceCount]


# ---------------------------------------------------------------------------
# Notebook runs (``POST /workspace/{id}/run``)
# ---------------------------------------------------------------------------


class WorkspaceRunRepo(BaseSchema):
    """The repository the notebooks are in."""

    dir: str = Field(
        description=(
            "The repository on the volume, as imported, inside the run's folder (e.g. "
            "the zip's <repo>-<ref>/). That folder is the notebooks' project: the run "
            "copies the repository's files there, except names it already has (e.g. the "
            "input and output folders), and runs the notebooks from there as they would "
            "from the repository, so their executed copies can be run again in "
            "JupyterLab. The repository is left as it is."
        )
    )


class WorkspaceRunSetup(BaseSchema):
    """How to set up the repository before the notebooks run; paths it doesn't have are skipped."""

    requirements: Optional[str] = Field(
        None, description="A requirements file in the repository, installed with pip first."
    )
    python_path: Optional[List[str]] = Field(
        None, description="Folders in the repository to put on PYTHONPATH."
    )
    install: Optional[List[str]] = Field(
        None,
        description=(
            "Candidates for installing the repository's own code; the first it has is "
            "used. A setup.py or pyproject.toml has its folder pip-installed; any other "
            ".py is run. A failure is logged and the run goes on."
        ),
    )


class WorkspaceRunResults(BaseSchema):
    """Where the run task's own products go on the volume."""

    notebooks: str = Field(
        description=(
            "Folder for the executed notebooks, created only if every notebook passes; "
            "if one fails, they are in <folder>.failed instead. To run them again in "
            "JupyterLab, it is their own folder in the project (e.g. <run "
            "folder>/notebooks): they replace the originals there."
        )
    )
    log: str = Field(
        description="The run's log file. The run is refused if it already exists."
    )


class WorkspaceRunRequest(BaseSchema):
    """What to run, how to set it up, and where its files go. All paths are relative."""

    repo: WorkspaceRunRepo
    setup: Optional[WorkspaceRunSetup] = None
    notebooks: List[str] = Field(
        min_length=1,
        description=(
            "The notebooks to run, relative to repo.dir, in this order. Each runs in its "
            "own folder in the project (see repo.dir); the run stops at the first that "
            "fails."
        ),
    )
    input_dir: Optional[str] = Field(
        None,
        description=(
            "The run's input on the volume, passed to the notebooks as their INPUT_DIR "
            "parameter, relative to the notebook's folder. Without it they use their own "
            "default (e.g. example data)."
        ),
    )
    output_dir: str = Field(
        description=(
            "Where the notebooks write their results on the volume, passed to them as "
            "their OUTPUT_DIR parameter, relative to the notebook's folder."
        )
    )
    results: WorkspaceRunResults
    image: Optional[str] = Field(
        None,
        description=(
            "The image to run the notebooks in: an OSB workspace application (e.g. "
            "netpyne) or an image from a trusted registry. Defaults to OSB's JupyterLab."
        ),
    )


class WorkspaceRunResponse(BaseSchema):
    workflow: str = Field(description="The run's Argo workflow name.")


# ---------------------------------------------------------------------------
# DANDI uploads (``/dandi/...``)
# ---------------------------------------------------------------------------


class DandiInstance(str, Enum):
    """The DANDI deployment, by its dandi-cli name."""

    dandi = "dandi"
    dandi_sandbox = "dandi-sandbox"
    ember_dandi = "ember-dandi"
    ember_dandi_sandbox = "ember-dandi-sandbox"


UUID_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
DANDISET_PATTERN = r"^[0-9]{6}$"
DANDI_USERNAME_DESCRIPTION = (
    "The stored DANDI credentials to sign the upload with, by name, among those lent to the "
    "token's client. May be left out when the client may use only one; ignored when the "
    "caller sends its own key in the dandi-api-key cookie."
)


class DandiUploadPart(BaseSchema):
    part_number: Optional[int] = None
    url: Optional[str] = Field(
        None, description="Presigned S3 URL the client PUTs this part's bytes to directly."
    )


class DandiUploadedPart(BaseSchema):
    part_number: Optional[int] = None
    size: Optional[int] = None
    etag: Optional[str] = Field(None, description="The ETag S3 returned for this part's PUT.")


class DandiUploadUrlsRequest(BaseSchema):
    instance: DandiInstance
    username: Optional[str] = Field(None, description=DANDI_USERNAME_DESCRIPTION)
    dandiset_id: str = Field(
        max_length=6,
        pattern=DANDISET_PATTERN,
        description="The dandiset to upload into, chosen by the client.",
    )
    filename: str = Field(min_length=1)
    size: int
    dandi_etag: str = Field(
        description=(
            "S3-multipart digest in DANDI's format (32 hex chars, a dash, the part "
            "count), computed by the client since the bytes never reach this server."
        )
    )


class DandiUploadUrlsResponse(BaseSchema):
    dandiset_id: str
    upload_id: Optional[str] = Field(
        None, description="Absent when the deployment already held this content."
    )
    path: str = Field(description="Asset path, built by OSB from the caller's id.")
    parts: List[DandiUploadPart]
    blob_id: Optional[str] = Field(
        None,
        description=(
            "Set only when the deployment already held this content (parts is then "
            "empty)."
        ),
    )


class DandiValidateUploadRequest(BaseSchema):
    instance: DandiInstance
    username: Optional[str] = Field(None, description=DANDI_USERNAME_DESCRIPTION)
    dandiset_id: str = Field(max_length=6, pattern=DANDISET_PATTERN)
    upload_id: Optional[str] = Field(
        None,
        max_length=36,
        pattern=UUID_PATTERN,
        description="Omitted when get_upload_urls returned a blob_id (nothing was uploaded).",
    )
    path: str = Field(min_length=1, description="The path get_upload_urls returned.")
    parts: Optional[List[DandiUploadedPart]] = Field(
        None, description="Omitted when get_upload_urls returned a blob_id."
    )
    blob_id: Optional[str] = Field(
        None,
        max_length=36,
        pattern=UUID_PATTERN,
        description="Echoed from get_upload_urls; when present, complete/validate are skipped.",
    )


class DandiValidateUploadResponse(BaseSchema):
    asset_id: str
    asset_path: str
    dandiset_id: Optional[str] = None
    download_url: str = Field(
        description=(
            "Where the asset's bytes can be fetched from, e.g. by OSB's workspace import."
        )
    )


# Readable aliases for internal use.
WorkspacesEnvelope = InlineResponse200
OSBRepositoriesEnvelope = InlineResponse2001
VolumeStoragesEnvelope = InlineResponse2002
TagsEnvelope = InlineResponse2003
