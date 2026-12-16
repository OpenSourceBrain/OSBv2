"""The adapters' credentials: the deployment's secrets, what the API controllers pass as ``auth_token``, what the
adapters send with it, and the command that checks the secrets."""

import io
import os
import unittest

from django.core.management import CommandError, call_command
from django.test import RequestFactory, SimpleTestCase

from workspaces.api import credentials
from workspaces.models import OSBRepository
from workspaces.services.osbrepository_adapters import adapter_secrets, githubadapter
from workspaces.services.osbrepository_adapters.adapter_secrets import AdapterSecret, AdapterSecretError
from workspaces.services.osbrepository_adapters.dandi import DandiAdapter
from workspaces.services.osbrepository_adapters.dandi import client as dandi_client
from workspaces.tests.config import mounted_secrets, workspaces_config

try:
    import responses
except ImportError:  # the test dependencies are not installed in the app image
    responses = None

VALUE = "0123456789abcdef0123456789abcdef01234567"
OWN = "fedcba9876543210fedcba9876543210fedcba98"
# What CloudHarness writes into a secret that nothing set.
RANDOM = "aB3dE5gH7jK9mN1pQ2rS"

EXAMPLE = AdapterSecret("example", "token", "an example token")


class SecretsTestCase(SimpleTestCase):
    """The workspaces secrets ``secrets`` mounted."""

    secrets = {"example-token": VALUE}

    def setUp(self):
        mounted = mounted_secrets(self.secrets)
        self.secrets_dir = mounted.__enter__()
        self.addCleanup(mounted.__exit__, None, None, None)

    def write(self, name, content):
        with open(os.path.join(self.secrets_dir, name), "w") as handle:
            handle.write(content)

    def remove(self, name):
        os.remove(os.path.join(self.secrets_dir, name))


class DeploymentValueTest(SecretsTestCase):
    def test_it_is_the_workspaces_secret_named_after_the_adapter_and_the_name(self):
        self.assertEqual(EXAMPLE.secret_name, "example-token")
        self.assertEqual(EXAMPLE.value(), VALUE)

    def test_surrounding_whitespace_is_dropped(self):
        self.write("example-token", f"  {VALUE}\n")
        self.assertEqual(EXAMPLE.value(), VALUE)

    def test_a_changed_value_applies_to_the_next_read(self):
        self.write("example-token", OWN)
        self.assertEqual(EXAMPLE.value(), OWN)

    def test_a_missing_or_empty_secret_is_an_error_naming_it_never_a_value(self):
        self.write("example-token", " \n")
        with self.assertRaises(AdapterSecretError) as raised:
            EXAMPLE.value()
        self.assertIn("workspaces secret example-token is empty", str(raised.exception))

        self.remove("example-token")
        with self.assertRaises(AdapterSecretError) as raised:
            EXAMPLE.value()
        self.assertIn("workspaces secret example-token is not mounted", str(raised.exception))

    def test_a_pipeline_variable_nobody_defined_is_an_error(self):
        self.write("example-token", "${{EXAMPLE_TOKEN}}")
        with self.assertRaises(AdapterSecretError) as raised:
            EXAMPLE.value()
        self.assertIn("unexpanded pipeline variable", str(raised.exception))

    def test_the_adapters_declare_their_secrets_dandis_one_per_stored_credentials(self):
        with workspaces_config():
            self.assertEqual({(s.adapter, s.name) for s in adapter_secrets.declared()}, {("github", "token")})
        credentials = {"key-holder": {"clients": ["some-client"], "instance": "ember-dandi"}}
        with workspaces_config(adapters={"dandi": {"uploads": {"credentials": credentials}}}):
            declared = {(s.adapter, s.name) for s in adapter_secrets.declared()}
            self.assertEqual(declared, {("github", "token"), ("dandi", "api-key-key-holder")})
            self.assertEqual(adapter_secrets.find("dandi", "api-key-key-holder").secret_name, "dandi-api-key-key-holder")
        with self.assertRaises(KeyError):
            adapter_secrets.find("github", "user")


def request(cookies=None, sec_fetch_site=None):
    headers = {"HTTP_SEC_FETCH_SITE": sec_fetch_site} if sec_fetch_site else {}
    built = RequestFactory().get("/api/osbrepository/1", **headers)
    built.COOKIES.update(cookies or {})
    return built


class CallerCredentialTest(SimpleTestCase):
    """credentials.caller_credential: what a controller may take from the caller's cookies."""

    def test_it_is_ignored_on_a_request_a_browser_marks_as_from_another_origin(self):
        # A page on another site, or on another OSB subdomain, can make a browser send OSB's cookies; the browser
        # says so in Sec-Fetch-Site. Clients that are not browsers send no such header.
        cases = {"same-origin": OWN, "none": OWN, None: OWN, "same-site": None, "cross-site": None}
        for site, expected in cases.items():
            with self.subTest(sec_fetch_site=site):
                got = credentials.caller_credential(request({"github-token": f" {OWN} "}, site), "github-token")
                self.assertEqual(got, expected)

    def test_an_empty_or_missing_cookie_is_none(self):
        self.assertIsNone(credentials.caller_credential(request({"github-token": " "}), "github-token"))
        self.assertIsNone(credentials.caller_credential(request(), "github-token"))


class RepositoryAuthTokenTest(SecretsTestCase):
    """credentials.repository_auth_token: what a controller passes to the adapter reading a repository."""

    secrets = {"github-token": VALUE}

    def test_github_gets_the_callers_token_else_the_deployments(self):
        self.assertEqual(credentials.repository_auth_token(request({"github-token": OWN}), "github"), OWN)
        self.assertEqual(credentials.repository_auth_token(request(), "github"), VALUE)
        self.assertEqual(
            credentials.repository_auth_token(request({"github-token": OWN}, "cross-site"), "github"), VALUE
        )

    def test_github_gets_none_without_either(self):
        self.remove("github-token")
        self.assertIsNone(credentials.repository_auth_token(request(), "github"))

    def test_the_other_types_get_none_whatever_the_caller_sends(self):
        cookies = {"github-token": OWN, "dandi-api-key": OWN}
        for repository_type in ("dandi", "figshare", "biomodels"):
            with self.subTest(repository_type=repository_type):
                self.assertIsNone(credentials.repository_auth_token(request(cookies), repository_type))


@unittest.skipIf(responses is None, "the `responses` package is not installed")
class AdaptersSendWhatTheyAreGivenTest(SimpleTestCase):
    """An adapter sends the auth_token it is given, and no credentials without one."""

    def github(self, auth_token=None):
        return githubadapter.GitHubAdapter(None, uri="https://github.com/OpenSourceBrain/OSBv2", auth_token=auth_token)

    def dandi(self, auth_token=None):
        repository = OSBRepository(name="Allen", uri="https://dandiarchive.org/dandiset/000029", repository_type="dandi")
        return DandiAdapter(repository, auth_token=auth_token)

    def sent(self, adapter, url):
        with responses.RequestsMock() as http:
            http.get(url, json={})
            adapter.get_json(url)
            return http.calls[0].request.headers.get("Authorization")

    def test_github(self):
        url = "https://api.github.com/repos/OpenSourceBrain/OSBv2/branches"
        self.assertEqual(self.sent(self.github(OWN), url), f"Bearer {OWN}")
        self.assertIsNone(self.sent(self.github(), url))

    def test_dandi(self):
        url = "https://api.dandiarchive.org/api/dandisets/000029/"
        self.assertEqual(self.sent(self.dandi(OWN), url), f"token {OWN}")
        self.assertIsNone(self.sent(self.dandi(), url))


@unittest.skipIf(responses is None, "the `responses` package is not installed")
class CommandTest(SecretsTestCase):
    secrets = {"dandi-api-key-key-holder": VALUE, "github-token": VALUE}
    TOKEN_URL = f"{dandi_client.DANDI_API_URLS['ember-dandi']}/auth/token/"

    def setUp(self):
        super().setUp()
        self.configure(clients=["some-client"], instance="ember-dandi")

    def configure(self, **credential):
        config = workspaces_config(adapters={"dandi": {"uploads": {"credentials": {"key-holder": credential}}}})
        config.__enter__()
        self.addCleanup(config.__exit__, None, None, None)

    def run_command(self, *args):
        out = io.StringIO()
        try:
            call_command("adapter_secrets", *args, stdout=out)
        except CommandError as exc:
            return out.getvalue(), exc
        return out.getvalue(), None

    def test_list_names_each_secret(self):
        out, _ = self.run_command("list")
        self.assertIn(
            "dandi api-key-key-holder: the DANDI API key of the stored credentials key-holder; "
            "the workspaces secret dandi-api-key-key-holder\n",
            out,
        )
        self.assertIn("github token: ", out)

    def test_check_tries_the_dandi_key_on_its_deployment_alone_and_never_prints_a_value(self):
        with responses.RequestsMock() as http:  # any other URL would fail the call
            http.get(self.TOKEN_URL, json={})
            out, error = self.run_command("check")
            self.assertEqual([call.request.headers["Authorization"] for call in http.calls], [f"token {VALUE}"])
        self.assertIsNone(error, out)
        self.assertIn("dandi api-key-key-holder (dandi-api-key-key-holder): set, and accepted by ember-dandi\n", out)
        self.assertIn("github token (github-token): set (no check against the service)\n", out)
        self.assertNotIn(VALUE, out)

    def test_check_fails_on_a_key_its_deployment_refuses(self):
        self.write("dandi-api-key-key-holder", RANDOM)
        with responses.RequestsMock() as http:
            http.get(self.TOKEN_URL, status=401, json={"detail": "Invalid token."})
            out, error = self.run_command("check", "dandi", "api-key-key-holder")
        self.assertIsNotNone(error)
        self.assertIn("ember-dandi does not accept it: was it ever set?", out)
        self.assertNotIn(RANDOM, out)

    def test_check_says_when_the_deployment_could_not_be_asked(self):
        with responses.RequestsMock() as http:
            http.get(self.TOKEN_URL, status=502)
            out, error = self.run_command("check", "dandi", "api-key-key-holder")
        self.assertIsNotNone(error)
        self.assertIn("ember-dandi could not be asked", out)

    def test_check_fails_without_the_keys_deployment(self):
        self.configure(clients=["some-client"])
        with responses.RequestsMock():  # nothing may be asked
            out, error = self.run_command("check", "dandi", "api-key-key-holder")
        self.assertIsNotNone(error)
        self.assertIn("adapters.dandi.uploads.credentials.key-holder.instance is ''", out)

    def test_check_fails_on_a_missing_secret(self):
        self.remove("github-token")
        out, error = self.run_command("check", "github", "token")
        self.assertIsNotNone(error)
        self.assertIn("github token (github-token): the workspaces secret github-token is not mounted", out)

    def test_unknown_secrets_and_half_named_ones_are_refused(self):
        for args in (("check", "dandi", "api-key"), ("check", "dandi")):
            with self.subTest(args=args):
                self.assertIsNotNone(self.run_command(*args)[1])


class SecretKeyTest(SimpleTestCase):
    """django_baseapp.settings: SECRET_KEY is the mounted workspaces secret, if there is one."""

    def secret_key(self, files):
        from django_baseapp import settings

        with mounted_secrets(files):
            return settings._secret_key(), settings.DEVELOPMENT_SECRET_KEY

    def test_the_mounted_secret_is_the_key(self):
        key, _ = self.secret_key({"django-secret-key": f"{RANDOM}\n"})
        self.assertEqual(key, RANDOM)

    def test_without_it_the_development_key_is_used(self):
        for files in ({}, {"django-secret-key": "  \n"}):
            with self.subTest(files=files):
                key, development = self.secret_key(files)
                self.assertEqual(key, development)
                self.assertTrue(key.startswith("django-insecure-"))
