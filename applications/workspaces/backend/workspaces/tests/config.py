"""Run code against a cloud-harness configuration, as a deployment provides it."""

import copy
import os
import tempfile
from contextlib import contextmanager
from unittest import mock

import yaml
from cloudharness.utils.config import CloudharnessConfig

ALLVALUES = os.path.join(os.path.dirname(__file__), "resources", "allvalues.yaml")


@contextmanager
def cloudharness_config(path=ALLVALUES):
    """Serve ``path`` as allvalues.yaml for the duration of the block."""
    with open(path) as handle:
        values = yaml.safe_load(handle)
    saved_values = CloudharnessConfig.allvalues
    saved_apps = CloudharnessConfig.__dict__.get("apps")
    CloudharnessConfig.allvalues = values
    if "apps" in CloudharnessConfig.__dict__:
        del CloudharnessConfig.apps  # cached by _get_apps
    try:
        yield values
    finally:
        CloudharnessConfig.allvalues = saved_values
        if "apps" in CloudharnessConfig.__dict__:
            del CloudharnessConfig.apps
        if saved_apps is not None:
            CloudharnessConfig.apps = saved_apps


@contextmanager
def workspaces_config(**settings):
    """The test allvalues.yaml, with ``settings`` added to the workspaces values
    (e.g. ``adapters={...}``), as a deployment's values.yaml would."""
    with cloudharness_config() as values:
        values["apps"]["workspaces"].update(copy.deepcopy(settings))
        yield values


@contextmanager
def mounted_secrets(files, app="workspaces"):
    """The CloudHarness secrets of ``app`` as a deployment mounts them: one file per secret, ``files`` mapping
    each name to its content. Yields the application's secrets directory, to change or remove them."""
    with tempfile.TemporaryDirectory() as root:
        directory = os.path.join(root, app)
        os.makedirs(directory)
        for name, content in files.items():
            with open(os.path.join(directory, name), "w") as handle:
                handle.write(content)
        with mock.patch("cloudharness.utils.secrets.SECRETS_PATH", root):
            yield directory
