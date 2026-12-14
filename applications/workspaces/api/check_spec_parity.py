#!/usr/bin/env python3
"""Compare the generated OpenAPI contract with the one the Flask app published.

Anything that would change the generated clients — a missing operation, a
renamed client method, a changed parameter or request body, a dropped security
requirement — is reported as an error. Differences that clients do not observe
are reported as warnings.

Usage::

    python check_spec_parity.py ../server/workspaces/openapi/openapi.yaml openapi.yaml
"""

import re
import sys

import yaml

METHODS = ("get", "put", "post", "delete", "patch", "options", "head")

# Deltas that are intentional and do not affect the generated clients.
ACCEPTED_DELTAS = {
    # The legacy `ResourceOrigin` was a discriminator-less oneOf that every
    # generator flattened into a single object; it is now declared flat.
    "components.schemas.ResourceOrigin",
    "components.schemas.RepositoryResource",
}


def camelize(value):
    parts = re.split(r"[^a-zA-Z0-9]+", value)
    parts = [p for p in parts if p]
    if not parts:
        return ""
    return parts[0][0].lower() + parts[0][1:] + "".join(p[:1].upper() + p[1:] for p in parts[1:])


def client_method_name(path, method, operation):
    """Approximate the method name openapi-generator gives an operation."""
    operation_id = operation.get("operationId")
    if operation_id:
        return camelize(operation_id)
    # Without an operationId the generator builds the name from the path.
    return camelize("_".join(re.split(r"[^a-zA-Z0-9]+", path) + [method]))


def _resolve(schemas, name, keyword, seen=None):
    """Collect a keyword across a schema's `allOf`/`$ref` composition."""
    seen = seen if seen is not None else set()
    if name in seen:
        return set()
    seen.add(name)

    collected = set()

    def walk(node):
        if not isinstance(node, dict):
            return
        if "$ref" in node:
            collected.update(
                _resolve(schemas, node["$ref"].split("/")[-1], keyword, seen)
            )
        for sub in node.get("allOf", []):
            walk(sub)
        value = node.get(keyword)
        if isinstance(value, dict):
            collected.update(value)
        elif isinstance(value, list):
            collected.update(value)

    walk(schemas.get(name, {}))
    return collected


def resolve_properties(schemas, name):
    return _resolve(schemas, name, "properties")


def resolve_required(schemas, name):
    return _resolve(schemas, name, "required")


def operations(spec):
    result = {}
    for path, item in (spec.get("paths") or {}).items():
        shared = item.get("parameters", [])
        for method in METHODS:
            if method not in item:
                continue
            operation = dict(item[method])
            operation["_parameters"] = list(shared) + list(
                operation.get("parameters", [])
            )
            result[(path, method)] = operation
    return result


def parameter_set(operation):
    return {
        (p.get("name"), p.get("in"), bool(p.get("required", p.get("in") == "path")))
        for p in operation["_parameters"]
    }


def body_signature(operation):
    body = operation.get("requestBody")
    if not body:
        return None
    content = body.get("content", {})
    signature = {}
    for content_type, media in content.items():
        schema = media.get("schema", {})
        if content_type == "multipart/form-data":
            signature[content_type] = tuple(sorted(schema.get("properties", {})))
        else:
            signature[content_type] = None
    return signature


def security_signature(operation):
    security = operation.get("security")
    if security is None:
        return None
    return tuple(sorted(tuple(sorted(entry)) for entry in security))


def main():
    old = yaml.safe_load(open(sys.argv[1]))
    new = yaml.safe_load(open(sys.argv[2]))

    old_ops, new_ops = operations(old), operations(new)
    errors, warnings = [], []

    missing = sorted(set(old_ops) - set(new_ops))
    added = sorted(set(new_ops) - set(old_ops))
    for path, method in missing:
        errors.append(f"missing operation: {method.upper()} {path}")
    for path, method in added:
        warnings.append(f"new operation: {method.upper()} {path}")

    for key in sorted(set(old_ops) & set(new_ops)):
        path, method = key
        where = f"{method.upper()} {path}"
        old_op, new_op = old_ops[key], new_ops[key]

        old_name = client_method_name(path, method, old_op)
        new_name = client_method_name(path, method, new_op)
        if old_name != new_name:
            errors.append(
                f"{where}: client method renamed {old_name!r} -> {new_name!r}"
            )

        # openapi-generator puts each operation in the client class of its first
        # tag (RestApi, DandiApi, RunApi...): another tag moves the method.
        old_tags, new_tags = old_op.get("tags") or [], new_op.get("tags") or []
        if old_tags[:1] != new_tags[:1]:
            errors.append(f"{where}: client class changed, tags {old_tags} -> {new_tags}")

        old_params, new_params = parameter_set(old_op), parameter_set(new_op)
        if old_params != new_params:
            dropped = old_params - new_params
            extra = new_params - old_params
            if dropped:
                errors.append(f"{where}: parameters dropped/changed: {sorted(dropped)}")
            if extra:
                warnings.append(f"{where}: extra parameters: {sorted(extra)}")

        old_body, new_body = body_signature(old_op), body_signature(new_op)
        if old_body != new_body:
            if old_body and not new_body:
                errors.append(f"{where}: request body removed")
            elif old_body and new_body:
                for content_type, properties in old_body.items():
                    if content_type not in new_body:
                        errors.append(f"{where}: content type {content_type} removed")
                    elif properties and properties != new_body[content_type]:
                        errors.append(
                            f"{where}: multipart fields {properties} -> "
                            f"{new_body[content_type]}"
                        )
            else:
                warnings.append(f"{where}: request body added")

        old_security, new_security = security_signature(old_op), security_signature(new_op)
        if old_security != new_security:
            errors.append(
                f"{where}: security {old_security} -> {new_security}"
            )

        old_codes = set((old_op.get("responses") or {}))
        new_codes = set((new_op.get("responses") or {}))
        if old_codes - new_codes:
            warnings.append(
                f"{where}: undocumented responses {sorted(old_codes - new_codes)}"
            )

    old_all = old.get("components", {}).get("schemas") or {}
    new_all = new.get("components", {}).get("schemas") or {}
    for name in sorted(set(old_all) - set(new_all)):
        if f"components.schemas.{name}" in ACCEPTED_DELTAS:
            continue
        warnings.append(f"schema not published: {name}")

    # Field-level comparison of the schemas both contracts publish. A dropped
    # property or a relaxed `required` changes the generated client's types.
    for name in sorted(set(old_all) & set(new_all)):
        if f"components.schemas.{name}" in ACCEPTED_DELTAS:
            continue
        old_props = resolve_properties(old_all, name)
        new_props = resolve_properties(new_all, name)
        dropped = old_props - new_props
        if dropped:
            errors.append(f"schema {name}: properties dropped {sorted(dropped)}")

        old_required = resolve_required(old_all, name)
        new_required = resolve_required(new_all, name)
        if old_required != new_required:
            errors.append(
                f"schema {name}: required {sorted(old_required)} -> "
                f"{sorted(new_required)}"
            )

    for warning in warnings:
        print(f"  WARN  {warning}")
    for error in errors:
        print(f"  ERROR {error}")

    print(
        f"\n{len(old_ops)} operations in the legacy contract, "
        f"{len(new_ops)} in the generated one; "
        f"{len(errors)} error(s), {len(warnings)} warning(s)."
    )
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
