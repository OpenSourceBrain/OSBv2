"""Guards the published contract against the one the Flask application served.

The check itself lives in ``api/check_spec_parity.py`` next to the generator, so
it can also be run from the command line; this wraps it as a test.
"""

import importlib.util
import io
import json
import os
import unittest
from contextlib import redirect_stdout

import yaml
from django.test import TestCase

from workspaces.api import api

APP_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..")
)
LEGACY_SPEC = os.path.join(APP_DIR, "server", "workspaces", "openapi", "openapi.yaml")
API_DIR = os.path.join(APP_DIR, "api")


def _load(module_name, path):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SpecParityTest(TestCase):
    @unittest.skipUnless(
        os.path.exists(LEGACY_SPEC),
        "the legacy specification is no longer in the tree",
    )
    def test_generated_contract_matches_the_legacy_one(self):
        postprocess = _load(
            "postprocess_spec", os.path.join(API_DIR, "postprocess_spec.py")
        )
        checker = _load(
            "check_spec_parity", os.path.join(API_DIR, "check_spec_parity.py")
        )

        # Run the same transformation the generator applies before publishing.
        exported = json.loads(json.dumps(api.get_openapi_schema()))
        exported["openapi"] = "3.0.3"
        postprocess.strip_api_prefix(exported)
        postprocess.strip_operation_id_prefix(exported)
        postprocess.rewrite_security(exported)
        published = postprocess.downgrade_to_30(exported)

        legacy = yaml.safe_load(open(LEGACY_SPEC))

        errors = self._compare(checker, legacy, published)
        self.assertEqual(errors, [], "\n".join(errors))

    def _compare(self, checker, legacy, published):
        """Re-run the command line checker and collect only its errors."""
        legacy_path = os.path.join(self._tmp(), "legacy.yaml")
        published_path = os.path.join(self._tmp(), "published.yaml")
        with open(legacy_path, "w") as handle:
            yaml.safe_dump(legacy, handle)
        with open(published_path, "w") as handle:
            yaml.safe_dump(published, handle)

        output = io.StringIO()
        with redirect_stdout(output):
            checker.main_argv = [legacy_path, published_path]
            import sys

            argv = sys.argv
            sys.argv = ["check_spec_parity", legacy_path, published_path]
            try:
                checker.main()
            finally:
                sys.argv = argv

        return [
            line.strip()[len("ERROR ") :]
            for line in output.getvalue().splitlines()
            if line.strip().startswith("ERROR")
        ]

    def _tmp(self):
        if not hasattr(self, "_tmpdir"):
            import tempfile

            self._tmpdir = tempfile.mkdtemp()
        return self._tmpdir
