from workspaces.schema import ResourceType


def get_pvc_name(workspace_id):
    return f"workspace-{workspace_id}"


def guess_resource_type(resource_path):
    if not resource_path:
        return None
    resource_path = resource_path.split("?")[0]
    extension = resource_path.split(".")[-1]
    if extension == "nwb":
        return ResourceType.e
    elif extension == "npjson":
        return ResourceType.m
    elif extension == "ipynb":
        return ResourceType.g
    return None
