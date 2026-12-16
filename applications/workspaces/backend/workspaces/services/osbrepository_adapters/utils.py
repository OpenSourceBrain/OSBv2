from cloudharness.utils.config import CloudharnessConfig

from workspaces.schema import RepositoryResourceNode


def adapter_config(adapter: str) -> dict:
    """An adapter's settings: ``adapters.<adapter>`` in the workspaces values.yaml, ``{}`` when unset.

    Deployment-specific choices (which clients an adapter serves) live there,
    never in the adapter's code. Credentials don't: they are secrets (adapter_secrets).
    """
    workspaces = (CloudharnessConfig.get_configuration() or {}).get("apps", {}).get("workspaces") or {}
    return (workspaces.get("adapters") or {}).get(adapter) or {}


def find_in_tree(t, name):
    for idx, item in enumerate(t):
        if item.resource.name == name:
            return item
    raise ValueError(f"{name} not in list")


def add_to_tree(tree, tree_path, **kwargs):
    for p in tree_path:
        try:
            tree = find_in_tree(tree.children, p)
        except ValueError:
            node = RepositoryResourceNode(resource=type(tree.resource)(name=p, **kwargs), children=[])
            tree.children.append(node)
            tree = node
