"""The DANDI key OSB signs uploads with, chosen by OSB, never by the caller.

It is kept in the `DANDI_API_KEY` attribute of the Keycloak user `maabcd-consortium`, encrypted
(Fernet: AES with an HMAC, base64 text) under a key derived from the accounts secret
`api_user_password`. Reading Keycloak (its admin console, database, backups or realm exports) is
therefore not enough to use the key: that secret is needed too. The attribute is read on every
call, so a re-encrypted or rotated key applies without a restart. The key never leaves OSB (no
response, log or error carries it).

Encrypt a key, or check the stored one, from inside the workspaces pod, where the secret is mounted:

    kubectl exec -it deploy/workspaces -- python -m workspaces.service.dandi_credentials encrypt
    kubectl exec -it deploy/workspaces -- python -m workspaces.service.dandi_credentials check

If `api_user_password` ever changes, the stored key no longer decrypts: encrypt it again.

Transitional: an attribute still holding the plain key is used, with a warning, until it is replaced
by its encrypted form. Remove that branch of `dandi_api_key` once every deployment's key is encrypted.
"""
import base64
import sys

from cloudharness import log as logger
from cloudharness.auth import UserNotFound
from cloudharness.utils.secrets import SecretNotFound, get_secret
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from workspaces.service.auth import get_auth_client

KEY_USERNAME = "maabcd-consortium"
KEY_ATTRIBUTE = "DANDI_API_KEY"
ENCRYPTION_SECRET = "api_user_password"
ENCRYPTION_SECRET_APP = "accounts"
# Ties the derived key to this one use: the same secret derives unrelated keys for anything else.
_HKDF_INFO = b"osb workspaces: DANDI_API_KEY attribute"
# Every Fernet token starts with these characters (version byte 0x80, then a timestamp below 2^32);
# a plain DANDI key never does.
_ENCRYPTED_PREFIX = "gAAAAA"


class DandiKeyMissing(Exception):
    """503: the deployment is misconfigured: no key, or one that can't be decrypted."""


class DandiKeyUnavailable(Exception):
    """503: Keycloak could not be reached."""


def _fernet() -> Fernet:
    try:
        secret = get_secret(ENCRYPTION_SECRET, ENCRYPTION_SECRET_APP).strip()
    except SecretNotFound as exc:
        raise DandiKeyMissing(f"the {ENCRYPTION_SECRET_APP} secret {ENCRYPTION_SECRET!r} is not mounted") from exc
    if not secret:
        raise DandiKeyMissing(f"the {ENCRYPTION_SECRET_APP} secret {ENCRYPTION_SECRET!r} is empty")
    derived = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=_HKDF_INFO).derive(secret.encode())
    return Fernet(base64.urlsafe_b64encode(derived))


def encrypt(api_key: str) -> str:
    """What to store in the attribute for this key."""
    return _fernet().encrypt(api_key.strip().encode()).decode()


def _stored_value() -> str:
    try:
        user = get_auth_client().get_user(KEY_USERNAME)
    except UserNotFound as exc:
        raise DandiKeyMissing(f"there is no user {KEY_USERNAME!r}") from exc
    except Exception as exc:  # noqa: BLE001 (any other failure means Keycloak couldn't be asked)
        raise DandiKeyUnavailable("Keycloak is not available") from exc
    # Keycloak keeps every attribute as a list of strings.
    value = ((user.attributes or {}).get(KEY_ATTRIBUTE) or [""])[0].strip()
    if not value:
        raise DandiKeyMissing(f"user {KEY_USERNAME!r} has no {KEY_ATTRIBUTE} attribute")
    return value


def dandi_api_key() -> str:
    value = _stored_value()
    if not value.startswith(_ENCRYPTED_PREFIX):
        logger.warning(
            "The %s attribute of %s holds the DANDI key in plain text: replace it with its encrypted "
            "form (python -m workspaces.service.dandi_credentials encrypt)", KEY_ATTRIBUTE, KEY_USERNAME,
        )
        return value
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken as exc:
        raise DandiKeyMissing(
            f"the {KEY_ATTRIBUTE} attribute of {KEY_USERNAME!r} does not decrypt with the current "
            f"{ENCRYPTION_SECRET!r}: encrypt the key again"
        ) from exc


def _main(argv: list) -> int:
    command = argv[1] if len(argv) > 1 else ""
    if command == "encrypt":
        import getpass
        api_key = getpass.getpass("DANDI API key (not echoed): ").strip()
        if not api_key:
            print("No key given.", file=sys.stderr)
            return 1
        print(f"Set the {KEY_ATTRIBUTE} attribute of the Keycloak user {KEY_USERNAME} to:", file=sys.stderr)
        print(encrypt(api_key))
        return 0
    if command == "check":
        try:
            encrypted = _stored_value().startswith(_ENCRYPTED_PREFIX)
            dandi_api_key()
        except (DandiKeyMissing, DandiKeyUnavailable) as exc:
            print(f"Not usable: {exc}", file=sys.stderr)
            return 1
        print("Encrypted, and it decrypts." if encrypted else "Usable, but stored in plain text: encrypt it.")
        return 0 if encrypted else 1
    print("usage: python -m workspaces.service.dandi_credentials encrypt|check", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
