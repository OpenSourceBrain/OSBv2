"""Repository pages of each provider, replayed from v2dev.

``recordings/repositories.json`` holds what the portal gets for a repository
page of each provider type the deployment had (GitHub is covered by the
lifecycle replay), and for the lookups its "add repository" dialog makes. The
provider APIs answer from ``recordings/repositories.yaml``.

On v2dev the Flask application failed (500) on both providers recorded here:

- BioModels: the "support both URLs" change built the pattern
  ``https://www.ebi.ac.uk/biomodels//(\\w+)``, which no URL matches. The
  Django adapter reads the model id from both the old (www.ebi.ac.uk/biomodels)
  and the new (biomodels.org) address and calls biomodels.org, where the old
  address redirects. These pages work.
- DANDI: the repository points at an EMBER-DANDI dandiset, which the read
  adapter (unlike the upload endpoints) does not know; it looks the dandiset up
  in the public archive and fails there. Both implementations fail alike.
"""

import re

from workspaces.tests.v2dev.replay import (
    ReplayTestCase,
    load,
    provider_http,
    query_params,
    seed_from_exchanges,
)

RECORDING = load("repositories")


class RepositoriesReplayTest(ReplayTestCase):
    recording_name = "repositories"

    @classmethod
    def setUpTestData(cls):
        seed_from_exchanges(RECORDING["exchanges"])

    def setUp(self):
        super().setUp()
        http = provider_http("repositories")
        http.__enter__()
        self.addCleanup(http.__exit__, None, None, None)

    def exchanges(self, name):
        return [e for e in RECORDING["exchanges"] if e["name"] == name]

    def test_listings(self):
        for exchange in self.exchanges("list dandi") + self.exchanges("list figshare") + self.exchanges("list biomodels"):
            with self.subTest(exchange["name"]):
                response = self.replay(exchange)
                self.assertEqual(response.status_code, 200)
                recorded = exchange["response"]["body"]["osbrepositories"]
                self.assertEqual([r["id"] for r in response.json()["osbrepositories"]], [r["id"] for r in recorded])
                for expected, actual in zip(recorded, response.json()["osbrepositories"]):
                    self.assertSameBody(expected, actual, exchange["name"])

    def test_biomodels_repository_page(self):
        for exchange in self.exchanges("repository biomodels") + self.exchanges("repository biomodels context"):
            with self.subTest(exchange["name"]):
                self.assertEqual(exchange["response"]["status"], 500)  # broken on Flask
                response = self.replay(exchange)
                self.assertEqual(response.status_code, 200, response.content)
                body = response.json()
                seeded = next(
                    r for e in self.exchanges("list biomodels") for r in e["response"]["body"]["osbrepositories"]
                    if f"/osbrepository/{r['id']}" == exchange["request"]["path"]
                )
                # The stored repository, as listed...
                self.assertSameBody(
                    seeded,
                    {k: v for k, v in body.items() if k in seeded or k not in (
                        "context_resources", "contexts", "description")},
                    exchange["name"],
                )
                # ...with what BioModels has for it.
                self.assertIn(seeded["default_context"], body["contexts"])
                self.assertTrue(body["description"])
                context = query_params(exchange["request"]["query"]).get("context") or seeded["default_context"]
                model_id = re.search(r"/(\w+)$", seeded["uri"].strip("/")).group(1)
                tree = body["context_resources"]
                self.assertEqual(tree["resource"]["path"], "/")
                self.assertEqual(tree["resource"]["ref"], context)
                self.assertTrue(tree["children"])
                for child in tree["children"]:
                    self.assertTrue(
                        child["resource"]["path"].startswith(
                            f"https://www.biomodels.org/model/download/{model_id}.{context}?filename="
                        ),
                        child["resource"]["path"],
                    )
                    self.assertEqual(child["resource"]["osbrepository_id"], seeded["id"])

    def test_biomodels_lookups(self):
        for exchange in self.exchanges("info biomodels") + self.exchanges("description biomodels"):
            with self.subTest(exchange["name"]):
                self.assertEqual(exchange["response"]["status"], 500)  # broken on Flask
                response = self.replay(exchange)
                self.assertEqual(response.status_code, 200, response.content)
                if exchange["request"]["path"].endswith("/info"):
                    info = response.json()
                    self.assertTrue(info["name"])
                    self.assertTrue(info["contexts"])
                else:
                    self.assertIsInstance(response.json(), str)
                    self.assertTrue(response.json())

    def test_dandi_on_ember_fails_as_it_did(self):
        names = ("repository dandi", "info dandi", "description dandi")
        for exchange in [e for name in names for e in self.exchanges(name)]:
            with self.subTest(exchange["name"]):
                response = self.replay(exchange)
                self.assertEqual(response.status_code, exchange["response"]["status"])

    def test_lookup_errors(self):
        for exchange in self.exchanges("info without uri") + self.exchanges("info unknown type"):
            with self.subTest(exchange["name"]):
                response = self.replay(exchange)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["title"], exchange["response"]["body"]["title"])
