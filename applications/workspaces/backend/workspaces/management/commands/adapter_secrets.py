"""List and check the credentials the repository adapters use.

See workspaces/services/osbrepository_adapters/adapter_secrets.py. Run it inside the workspaces pod, where the
deployment's secrets are mounted::

    kubectl exec deploy/workspaces -- python manage.py adapter_secrets list
    kubectl exec deploy/workspaces -- python manage.py adapter_secrets check

``check`` reports, for each declared credential, whether the deployment's value is set and, for those that can
be tried (the DANDI key), whether the service accepts it. It never prints a value, and exits non-zero when any
value is missing or refused.
"""

from django.core.management.base import BaseCommand, CommandError

from workspaces.services.osbrepository_adapters import adapter_secrets


class Command(BaseCommand):
    help = "List and check the credentials the repository adapters use."

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["list", "check"])
        parser.add_argument("adapter", nargs="?", help="e.g. dandi")
        parser.add_argument("name", nargs="?", help="e.g. api-key")

    def handle(self, action, adapter=None, name=None, **options):
        if action == "list":
            return self._list()
        if adapter and not name:
            raise CommandError("check takes no arguments, or the adapter and the secret's name")
        return self._check([self._find(adapter, name)] if adapter else adapter_secrets.declared())

    def _find(self, adapter, name):
        try:
            return adapter_secrets.find(adapter, name)
        except KeyError as exc:
            raise CommandError(exc.args[0]) from exc

    def _list(self):
        for secret in adapter_secrets.declared():
            self.stdout.write(f"{secret}: {secret.description}; the {adapter_secrets.APP_NAME} secret {secret.secret_name}")

    def _check(self, secrets):
        failures = 0
        for secret in secrets:
            ok, status = self._status(secret)
            failures += not ok
            self.stdout.write(f"{secret} ({secret.secret_name}): {status}")
        if failures:
            raise CommandError(f"{failures} secret(s) are missing or refused")

    @staticmethod
    def _status(secret) -> tuple[bool, str]:
        try:
            value = secret.value()
            if secret.verify is None:
                return True, "set (no check against the service)"
            return True, f"set, and {secret.verify(value)}"
        except adapter_secrets.AdapterSecretError as exc:
            return False, str(exc)
