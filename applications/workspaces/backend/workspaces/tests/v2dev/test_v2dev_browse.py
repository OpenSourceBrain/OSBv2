"""The portal's browsing traffic, replayed against the Django application.

``recordings/browse.json`` holds what the portal asked the Flask implementation
on v2dev while browsing — home page tabs, workspace and repository lists,
searches, a user's page, a public workspace — anonymously and as an
administrator, plus the edge cases a client can hit (paging past the end,
missing objects, writes without a token).

The database is seeded with every object those answers show, then each request
is replayed as the same caller. A list can only be compared item for item when
the recording shows every object it could contain: always for a first page
(the recorded page *is* the first page of any subset that contains it), and for
later pages and totals when the recorded pages add up to the recorded total.
"""

import re
from collections import defaultdict

from workspaces.tests.v2dev.replay import ReplayTestCase, load, query_params, seed_from_exchanges

RECORDING = load("browse")

LIST_KEYS = {
    "/workspace": "workspaces",
    "/osbrepository": "osbrepositories",
    "/tag": "tags",
    "/volumestorage": "volumestorages",
}

# Where the Django application deliberately answers differently. Keyed by
# (caller, method, path, query); the value is the status it answers and why.
DIVERGENCES = {
    (None, "GET", "/workspace", "page=1&per_page=24&q=publicable%3Dfalse"): (
        200,
        "Flask compared the boolean column with the string 'false', which skipped the "
        "visibility filter: anonymous callers got every private workspace. Only public "
        "workspaces are visible anonymously, so none are both public and private.",
    ),
    (None, "GET", "/tag/999999999", ""): (404, "Flask answered 200 with an empty object."),
    ("me", "GET", "/workspaceresource/999999999", ""): (
        404,
        "Flask crashed (500) dereferencing the missing resource.",
    ),
    ("me", "GET", "/osbrepository/999999999", ""): (
        404,
        "Flask crashed (500) dereferencing the missing repository.",
    ),
}

# Bodies that are not compared: the Flask probes answered a generator stub.
UNCOMPARED_BODIES = {"/live", "/ready"}


def _without_page(query):
    return re.sub(r"(^|&)page=\d+", "", query)


def _coverage(exchanges):
    """For each list query, whether its recorded pages show its whole result."""
    seen = defaultdict(set)
    totals = {}
    for exchange in exchanges:
        body = exchange["response"]["body"]
        key = LIST_KEYS.get(exchange["request"]["path"])
        if exchange["response"]["status"] != 200 or not key or not isinstance(body, dict):
            continue
        signature = (exchange["user"], exchange["request"]["path"], _without_page(exchange["request"]["query"]))
        seen[signature] |= {item["id"] for item in body[key]}
        totals[signature] = body["pagination"]["total"]
    return {signature: len(ids) == totals[signature] for signature, ids in seen.items()}


COVERAGE = _coverage(RECORDING["exchanges"])
SEEDED_TAG_IDS = set()


class BrowseReplayTest(ReplayTestCase):
    recording_name = "browse"

    @classmethod
    def setUpTestData(cls):
        seed_from_exchanges(RECORDING["exchanges"])
        from workspaces import models

        SEEDED_TAG_IDS.update(models.Tag.objects.values_list("id", flat=True))

    def check(self, exchange):
        request, recorded = exchange["request"], exchange["response"]
        signature = (exchange["user"], request["method"], request["path"], request["query"])
        response = self.replay(exchange)
        actual = self.body(response)
        context = f"{request['method']} {request['path']}?{request['query']} as {exchange['user'] or 'anonymous'}"

        if signature in DIVERGENCES:
            status, reason = DIVERGENCES[signature]
            self.assertEqual(response.status_code, status, f"{context}: {reason}\n{actual}")
            if signature[2] == "/workspace":
                self.assertEqual(actual["workspaces"], [], f"{context}: {reason}")
            return

        self.assertEqual(response.status_code, recorded["status"], f"{context}\n{actual}")
        if recorded["status"] != 200 or request["path"] in UNCOMPARED_BODIES:
            return

        key = LIST_KEYS.get(request["path"])
        if key:
            self.check_list(exchange, actual, key, context)
        elif request["path"] == "/user-resource-counts":
            self.check_counts(recorded["body"], actual, context)
        else:
            self.assertSameBody(recorded["body"], actual, context)

    def check_list(self, exchange, actual, key, context):
        recorded = exchange["response"]["body"]
        params = query_params(exchange["request"]["query"])
        page = int(params.get("page", 1))
        signature = (exchange["user"], exchange["request"]["path"], _without_page(exchange["request"]["query"]))
        complete = COVERAGE[signature]

        self.assertEqual(actual["pagination"]["current_page"], recorded["pagination"]["current_page"], context)
        comparable = complete or page == 1
        if key == "tags" and not comparable:
            # Tags have no timestamp and are listed in id order: a later page
            # is reproducible when every smaller id is seeded.
            largest = max((t["id"] for t in recorded[key]), default=0)
            comparable = set(range(1, largest)) <= SEEDED_TAG_IDS
        if comparable:
            self.assertEqual(
                [item["id"] for item in actual[key]],
                [item["id"] for item in recorded[key]],
                f"{context}: other items or order",
            )
            for expected, item in zip(recorded[key], actual[key]):
                self.assertSameBody(expected, item, f"{context}: item {expected['id']}")
        if complete:
            self.assertEqual(actual["pagination"], recorded["pagination"], context)
        else:
            # Only part of the result was seeded: at most as many as recorded.
            self.assertLessEqual(actual["pagination"]["total"], recorded["pagination"]["total"], context)
            self.assertGreaterEqual(actual["pagination"]["total"], len(recorded[key]), context)

    def check_counts(self, recorded, actual, context):
        # Every workspace is seeded (the administrator's listing shows them all),
        # repositories only in part.
        for user_id, counts in recorded.items():
            if counts["workspaces"]:
                self.assertEqual(actual.get(user_id, {}).get("workspaces"), counts["workspaces"], f"{context}: {user_id}")
        for user_id, counts in actual.items():
            self.assertLessEqual(counts["repositories"], recorded.get(user_id, {}).get("repositories", 0), context)


def _test_name(index, exchange):
    request = exchange["request"]
    who = "me" if exchange["user"] else "anonymous"
    slug = re.sub(r"[^a-z0-9]+", "_", f"{request['method']} {request['path']} {request['query']}".lower()).strip("_")
    return f"test_{index:02d}_{who}_{slug}"[:120]


for _index, _exchange in enumerate(RECORDING["exchanges"]):
    def _test(self, exchange=_exchange):
        self.check(exchange)

    _test.__doc__ = _exchange["name"]
    setattr(BrowseReplayTest, _test_name(_index, _exchange), _test)
