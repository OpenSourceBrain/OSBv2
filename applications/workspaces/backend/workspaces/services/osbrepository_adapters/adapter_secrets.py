"""The deployment's credentials for the repository adapters: where each one is kept, and how it is read.

A credential the deployment holds for an adapter (an API key, a token) is declared once, as an
``AdapterSecret``, and listed in the adapter's ``secrets``::

    TOKEN = AdapterSecret("github", "token", "the GitHub token OSB reads repositories with")

    class GitHubAdapter:
        secrets = (TOKEN,)

``TOKEN.value()`` reads it each time it is needed. Nothing is cached, so a changed value applies to the next
call. It is the workspaces CloudHarness secret named ``<adapter>-<name>`` (``github-token``), declared in
``harness.secrets`` of the workspaces values.yaml, set by the pipeline from a Codefresh variable
(``GITHUB_TOKEN``), and mounted into the pod as a file, like any other CloudHarness secret.

An adapter whose credentials depend on the configuration (the DANDI adapter's, one per stored credentials) gives
``secrets`` as a function returning them.

An adapter sends only the credential it is given, as ``auth_token``: the API controllers decide which one,
the caller's or the deployment's (``workspaces/api/credentials.py``). No value ever leaves OSB: no response,
log line or error message carries it.

Operators list the declared credentials and check the deployment's values from inside the workspaces pod::

    python manage.py adapter_secrets list
    python manage.py adapter_secrets check
"""

from dataclasses import dataclass, field
from typing import Callable, Optional

from cloudharness.utils.secrets import SecretNotFound, get_secret

# The CloudHarness application whose secrets hold the adapters' credentials.
APP_NAME = "workspaces"


class AdapterSecretError(Exception):
    """The deployment's value can't be used. The message says why and never holds the value."""


@dataclass(frozen=True)
class AdapterSecret:
    adapter: str
    name: str
    description: str
    #: Optional: tries the value against the service, for ``manage.py adapter_secrets check``. Returns what
    #: accepted it, or raises AdapterSecretError. CloudHarness writes 20 random characters into a secret that
    #: nothing set, so a value being present proves nothing.
    verify: Optional[Callable[[str], str]] = field(default=None, compare=False, repr=False)

    def __str__(self):
        return f"{self.adapter} {self.name}"

    @property
    def secret_name(self) -> str:
        """The CloudHarness secret holding the value."""
        return f"{self.adapter}-{self.name}"

    def value(self) -> str:
        """The deployment's value, in plain text: keep it out of responses, logs and errors."""
        try:
            value = get_secret(self.secret_name, APP_NAME).strip()
        except SecretNotFound as exc:
            raise AdapterSecretError(f"the {APP_NAME} secret {self.secret_name} is not mounted ({self})") from exc
        if not value:
            raise AdapterSecretError(f"the {APP_NAME} secret {self.secret_name} is empty ({self})")
        if value.startswith("${{"):
            # What a Codefresh pipeline may pass on for a variable it does not define (not verified).
            raise AdapterSecretError(
                f"the {APP_NAME} secret {self.secret_name} holds an unexpanded pipeline variable: define it in "
                f"the Codefresh pipeline ({self})"
            )
        return value


def declared() -> list[AdapterSecret]:
    """Every secret the adapters declare, in their ``secrets``."""
    from workspaces.services.osbrepository_adapters import ADAPTERS

    found = []
    for adapter in ADAPTERS.values():
        secrets = getattr(adapter, "secrets", ())
        found.extend(secrets() if callable(secrets) else secrets)
    return found


def find(adapter: str, name: str) -> AdapterSecret:
    for secret in declared():
        if (secret.adapter, secret.name) == (adapter, name):
            return secret
    raise KeyError(f"no adapter declares a secret {adapter} {name}")
