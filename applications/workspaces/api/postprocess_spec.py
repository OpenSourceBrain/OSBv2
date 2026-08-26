#!/usr/bin/env python3
"""Turn the schema django-ninja exports into the published OpenAPI contract.

Django-ninja emits OpenAPI 3.1 with the paths carrying the ``/api`` mount
prefix. The published contract — which the checked-in clients are generated
from, and which openapi-generator 5.1.0 must be able to read — is 3.0 with bare
paths and ``/api`` declared as the server. This script bridges the two.

Usage::

    python postprocess_spec.py openapi.json openapi.yaml
"""

import json
import sys
from copy import deepcopy

import yaml

API_PREFIX = "/api"
OPERATION_ID_PREFIX = "workspaces_api_"

INFO = {
    "title": "OSB Workspaces manager API",
    "version": "0.2.0",
    "description": "Opensource Brain Platform - Reference Workspaces manager API",
    "license": {"name": "UNLICENSED"},
}

SERVERS = [{"url": "/api", "description": "SwaggerHub API Auto Mocking"}]

TAGS = [
    {"name": "rest", "description": "rest API for Workspaces manager"},
    {"name": "Producer", "description": "Producer"},
    {"name": "Consumer", "description": "Consumer"},
    {"name": "Client", "description": "Client"},
]

SECURITY_SCHEMES = {
    "bearerAuth": {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "JWT",
        "x-bearerInfoFunc": "cloudharness.auth.AuthClient.decode_token",
    }
}


def strip_api_prefix(spec):
    paths = {}
    for path, item in spec.get("paths", {}).items():
        if path.startswith(API_PREFIX):
            path = path[len(API_PREFIX) :] or "/"
        paths[path] = item
    spec["paths"] = paths


def strip_operation_id_prefix(spec):
    for item in spec.get("paths", {}).values():
        for operation in item.values():
            if not isinstance(operation, dict):
                continue
            operation_id = operation.get("operationId", "")
            if operation_id.startswith(OPERATION_ID_PREFIX):
                operation["operationId"] = operation_id[len(OPERATION_ID_PREFIX) :]


# Reads that behave differently for a logged-in caller. Declaring both an empty
# and a bearer requirement keeps them reachable anonymously while telling the
# generated clients to send the token whenever they have one — without it, a
# logged-in user would only ever see public workspaces.
OPTIONAL_AUTH_OPERATIONS = {
    ("/workspace", "get"),
    ("/workspace/{id}", "get"),
    ("/workspace/{id}/open", "get"),
}


def rewrite_security(spec):
    """Publish the bearer scheme under the name the legacy contract used."""
    components = spec.setdefault("components", {})
    components["securitySchemes"] = deepcopy(SECURITY_SCHEMES)

    for path, item in spec.get("paths", {}).items():
        for method, operation in item.items():
            if not isinstance(operation, dict):
                continue
            if (path, method) in OPTIONAL_AUTH_OPERATIONS:
                operation["security"] = [{}, {"bearerAuth": []}]
            elif "security" in operation:
                operation["security"] = [{"bearerAuth": []}]


def downgrade_to_30(node):
    """Rewrite the 3.1-only constructs openapi-generator 5.x cannot read."""
    if isinstance(node, list):
        return [downgrade_to_30(item) for item in node]
    if not isinstance(node, dict):
        return node

    node = {key: downgrade_to_30(value) for key, value in node.items()}

    # `anyOf: [X, {type: null}]` is 3.1's way of spelling a nullable X.
    any_of = node.get("anyOf")
    if isinstance(any_of, list):
        non_null = [s for s in any_of if s != {"type": "null"}]
        if len(non_null) < len(any_of):
            node.pop("anyOf")
            node["nullable"] = True
            if len(non_null) == 1:
                merged = non_null[0]
                if "$ref" in merged:
                    # In 3.0 a $ref ignores its siblings, so a nullable
                    # reference is published as a plain one — which is how the
                    # legacy contract spelled these properties too.
                    description = node.get("description")
                    node = {"$ref": merged["$ref"]}
                    if description:
                        node["description"] = description
                else:
                    node.update(merged)
            elif non_null:
                node["anyOf"] = non_null

    # `type: [X, "null"]`
    node_type = node.get("type")
    if isinstance(node_type, list):
        non_null = [t for t in node_type if t != "null"]
        if len(non_null) < len(node_type):
            node["nullable"] = True
        node["type"] = non_null[0] if non_null else "string"

    if "const" in node:
        node["enum"] = [node.pop("const")]

    if "examples" in node and "properties" not in node:
        examples = node.pop("examples")
        if isinstance(examples, list) and examples:
            node["example"] = examples[0]

    for keyword in ("exclusiveMinimum", "exclusiveMaximum"):
        if isinstance(node.get(keyword), (int, float)):
            bound = node.pop(keyword)
            node["minimum" if keyword == "exclusiveMinimum" else "maximum"] = bound
            node[keyword] = True

    return node


def main():
    source, destination = sys.argv[1], sys.argv[2]
    with open(source) as handle:
        spec = json.load(handle)

    spec["openapi"] = "3.0.3"
    spec["info"] = deepcopy(INFO)
    spec["servers"] = deepcopy(SERVERS)
    spec["tags"] = deepcopy(TAGS)

    strip_api_prefix(spec)
    strip_operation_id_prefix(spec)
    rewrite_security(spec)
    spec = downgrade_to_30(spec)

    with open(destination, "w") as handle:
        yaml.safe_dump(spec, handle, sort_keys=True, default_flow_style=False)
    print(f"Wrote {destination}")


if __name__ == "__main__":
    main()
