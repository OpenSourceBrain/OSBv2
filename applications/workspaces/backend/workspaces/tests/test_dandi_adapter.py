"""DANDI adapter test, replayed from a recorded set of HTTP responses.

Re-record the fixture with::

    python -m workspaces.tests.test_dandi_adapter
"""

import os
import unittest

from workspaces.schema import OSBRepository
from workspaces.services.osbrepository_adapters.dandiadapter import DandiAdapter

try:
    import responses
    from responses import _recorder
except ImportError:  # the test dependencies are not installed in the app image
    responses = None

HERE = os.path.dirname(os.path.realpath(__file__))
RESPONSES_FILE = os.path.join(HERE, "resources", "dandi.toml")


def repository():
    return OSBRepository(
        id=1,
        name="Allen",
        uri="https://gui.dandiarchive.org/dandiset/000029",
        repository_type="dandi",
        content_types="experimental",
    )


@unittest.skipIf(responses is None, "the `responses` package is not installed")
class DandiAdapterTest(unittest.TestCase):
    def test_resources_are_arranged_into_a_tree(self):
        with responses.RequestsMock() as mock:
            mock._add_from_file(file_path=RESPONSES_FILE)
            adapter = DandiAdapter(repository())

            contexts = adapter.get_contexts()
            self.assertTrue(contexts)

            resources = adapter.get_resources(contexts[0])

        self.assertTrue(resources)
        self.assertEqual(len(resources.children), 4)

        first = resources.children[0]
        self.assertEqual(first.resource.name, "sub-anm369962")
        self.assertEqual(len(first.children), 1)

        asset = first.children[0].resource
        self.assertEqual(asset.name, "sub-anm369962_behavior+ecephys.nwb")
        self.assertTrue(asset.path)


def record_resources():
    """Re-record `resources/dandi.toml` against the live DANDI API."""

    @_recorder.record(file_path=RESPONSES_FILE)
    def _record():
        adapter = DandiAdapter(
            OSBRepository(
                id=1,
                name="Allen",
                uri="https://gui.dandiarchive.org/#/dandiset/000029",
                repository_type="dandi",
                content_types="experimental",
            )
        )
        contexts = adapter.get_contexts()
        assert contexts
        adapter.get_resources(contexts[0])

    _record()


if __name__ == "__main__":
    record_resources()
