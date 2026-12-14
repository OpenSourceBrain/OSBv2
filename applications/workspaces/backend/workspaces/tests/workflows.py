"""Capturing the Argo workflows the application submits, and comparing them.

Tests run the real workflow-building code (cloudharness operations and tasks)
and only intercept the final submission, so what is compared is the spec Argo
would receive. ``signature`` keeps what OSB decides — which tasks run in which
order, in which image, with which environment, on which volumes, next to which
workspace — and leaves out what cloud-harness adds the same way to every
workflow (tolerations, node affinity, image tags, generated name suffixes).
"""

import re
from contextlib import contextmanager
from types import SimpleNamespace
from unittest import mock

# Generated suffixes: uuid4()[:8] in OSB task names.
_SUFFIX = re.compile(r"-[0-9a-f]{8}$")
# Variables cloud-harness copies into every task from the server's environment,
# some of them secrets: never part of a recording. CF_* are the Codefresh build
# variables (CF_BRANCH_TAG_NORMALIZED, ...) present only when the tests run in CI.
_UNCOMPARED_ENV = re.compile(r"^(CH|CF)_|SECRET|PASSWORD|TOKEN|KEY", re.IGNORECASE)


def template_name(name):
    return _SUFFIX.sub("", name) if name else name


def image_name(reference):
    """``gcr.io/metacellllc/osb/workspaces-github-copy:abc`` -> ``workspaces-github-copy``."""
    if not reference:
        return reference
    return reference.rsplit("/", 1)[-1].split(":", 1)[0]


def _volume(volume):
    if "persistentVolumeClaim" in volume:
        return [volume["name"], "pvc", volume["persistentVolumeClaim"]["claimName"]]
    if "configMap" in volume:
        return [volume["name"], "configMap", volume["configMap"]["name"]]
    if "secret" in volume:
        return [volume["name"], "secret", volume["secret"]["secretName"]]
    return [volume["name"], sorted(k for k in volume if k != "name")[0], None]


def _template(template):
    signature = {"labels": dict((template.get("metadata") or {}).get("labels") or {})}
    if template.get("steps") is not None:
        signature["steps"] = [[template_name(step["template"]) for step in group] for group in template["steps"]]
    body = template.get("container") or template.get("script")
    if body:
        signature.update(
            kind="container" if "container" in template else "script",
            image=image_name(body.get("image")),
            command=body.get("command"),
            args=body.get("args"),
            source=body.get("source"),
            # Argo drops empty values: "" and absent are the same.
            env={
                e["name"]: e.get("value", "")
                for e in body.get("env") or []
                if "valueFrom" not in e and not _UNCOMPARED_ENV.search(e["name"])
            },
            mounts=sorted([m["name"], m["mountPath"]] for m in body.get("volumeMounts") or []),
            resources=body.get("resources") or {},
            retry=(template.get("retryStrategy") or {}).get("limit"),
        )
    return signature


def signature(spec):
    """What OSB decides in a workflow spec, ready to compare."""
    pod_affinity = (spec.get("affinity") or {}).get("podAffinity") or {}
    colocated = sorted(
        [expression["key"], expression["values"]]
        for term in pod_affinity.get("requiredDuringSchedulingIgnoredDuringExecution") or []
        for expression in term["labelSelector"].get("matchExpressions") or []
    )
    return {
        "entrypoint": template_name(spec["entrypoint"]),
        "onExit": template_name(spec.get("onExit")),
        "ttlStrategy": spec.get("ttlStrategy"),
        "volumes": sorted(_volume(v) for v in spec.get("volumes") or []),
        "colocated_with": colocated,
        "templates": {template_name(t["name"]): _template(t) for t in spec["templates"]},
    }


@contextmanager
def captured_workflows(running=()):
    """Collect the specs submitted to Argo; ``running`` is what Argo lists as running.

    Yields a list the submitted workflow documents are appended to.
    """
    submitted = SubmittedWorkflows()

    def submit(workflow, **kwargs):
        submitted.append(workflow)
        name = f"{workflow['metadata']['generateName']}{len(submitted):05d}"
        return SimpleNamespace(name=name, status="Pending", raw=None)

    def list_workflows(status=None, **kwargs):
        return SimpleNamespace(items=[w for w in running_list if status in (None, w.status)])

    running_list = list(running)
    with mock.patch("cloudharness.workflows.argo_service.submit_workflow", side_effect=submit), \
            mock.patch("workspaces.services.workflow_service.get_workflows", side_effect=list_workflows), \
            mock.patch("cloudharness.workflows.argo_service.delete_workflow"):
        submitted.running = running_list
        yield submitted


class SubmittedWorkflows(list):
    """The submitted workflows, plus the list of running ones a test can change."""


def running_workflow(workspace_id, progress="0/1", name="osb-copy-tasks-jobxxxxx"):
    """A workflow as ``argo_service.get_workflows`` lists it while it runs."""
    return SimpleNamespace(
        name=name,
        status="Running",
        raw=SimpleNamespace(
            spec=SimpleNamespace(
                templates=[SimpleNamespace(metadata=SimpleNamespace(labels={"workspace": str(workspace_id)}))]
            ),
            status=SimpleNamespace(progress=progress),
        ),
    )
