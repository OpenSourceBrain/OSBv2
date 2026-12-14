"""Run code against a cloud-harness configuration, as a deployment provides it."""

import os
from contextlib import contextmanager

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
