"""API tests run against a deployed workspaces application.

The schemathesis fuzzing itself is driven by the generated `st run` step; these
are the checks that need to assert something specific.
"""

import os

import schemathesis as st

from cloudharness_test import apitest_init  # noqa: F401  performs the default authorization

app_url = os.environ.get("APP_URL", "http://workspaces.ch.local/api")

try:
    schema = st.from_uri(app_url + "/openapi.json")
except Exception:
    # APP_URL may or may not already include the /api mount point.
    schema = st.from_uri(app_url.replace("/api", "") + "/openapi.json")


@schema.parametrize(endpoint="/live")
def test_live(case):
    response = case.call()
    assert response.status_code == 200, "the application reports itself as unhealthy"


@schema.parametrize(endpoint="/ready")
def test_ready(case):
    response = case.call()
    assert response.status_code == 200, "the application is not ready to serve requests"


@schema.parametrize(endpoint="/workspace$")
def test_workspaces_are_listable_anonymously(case):
    """Public workspace browsing must work without a token.

    The gatekeeper white-lists this route; a regression there breaks every
    logged-out page of the portal.
    """
    if case.method.upper() != "GET":
        return
    case.headers = {k: v for k, v in (case.headers or {}).items() if k != "Authorization"}
    response = case.call()
    assert response.status_code == 200, response.text
    assert "workspaces" in response.json()
