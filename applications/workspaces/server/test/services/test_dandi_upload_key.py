"""The key OSB signs DANDI uploads with: where it comes from, and who may have OSB use it."""
import os
from unittest import mock

import jsonschema
import pytest
import yaml

HERE = os.path.dirname(os.path.realpath(__file__))
os.environ.setdefault("CH_VALUES_PATH", os.path.join(os.path.dirname(HERE), "values.yaml"))

from cloudharness.auth import UserNotFound  # noqa: E402
from connexion.json_schema import Draft4RequestValidator  # noqa: E402
from cloudharness.utils.secrets import SecretNotFound  # noqa: E402

from workspaces.controllers import dandi_controller  # noqa: E402
from workspaces.service import dandi_credentials  # noqa: E402

SPEC = os.path.join(os.path.dirname(HERE), "..", "workspaces", "openapi", "openapi.yaml")
KEY = "0123456789abcdef0123456789abcdef01234567"
ACCOUNTS_SECRET = "aB3dE5gH7jK9mN1pQ2rS"  # api_user_password: CloudHarness generates 20 letters and digits
SUB = "6a1b2c3d-0000-4000-8000-000000000001"


def _secret(value=ACCOUNTS_SECRET):
    def get_secret(name, app_name=None):
        assert (name, app_name) == ("api_user_password", "accounts")
        if value is None:
            raise SecretNotFound(name, app_name)
        return value
    return mock.patch.object(dandi_credentials, "get_secret", side_effect=get_secret)


def _keycloak(attributes=None, error=None):
    client = mock.Mock()
    if error:
        client.get_user.side_effect = error
    else:
        client.get_user.return_value = mock.Mock(attributes=attributes)
    return mock.patch.object(dandi_credentials, "get_auth_client", return_value=client), client


def _encrypted(key=KEY, secret=ACCOUNTS_SECRET):
    with _secret(secret):
        return dandi_credentials.encrypt(key)


# --- where the key comes from -------------------------------------------------------------------

def test_the_stored_key_is_encrypted_text_that_holds_no_trace_of_the_key():
    stored = _encrypted()
    assert stored.startswith("gAAAAA")
    assert KEY not in stored and ACCOUNTS_SECRET not in stored


def test_the_encrypted_attribute_of_the_consortium_user_decrypts_to_the_key():
    patch_kc, client = _keycloak(attributes={"DANDI_API_KEY": [_encrypted() + "\n"]})
    with _secret(), patch_kc:
        assert dandi_credentials.dandi_api_key() == KEY
    client.get_user.assert_called_once_with("maabcd-consortium")


def test_a_key_encrypted_under_another_secret_is_a_missing_key_that_names_neither():
    stored = _encrypted(secret="another-secret-value")
    patch_kc, _ = _keycloak(attributes={"DANDI_API_KEY": [stored]})
    with _secret(), patch_kc, pytest.raises(dandi_credentials.DandiKeyMissing, match="encrypt the key again") as exc:
        dandi_credentials.dandi_api_key()
    assert stored not in str(exc.value) and ACCOUNTS_SECRET not in str(exc.value)


def test_a_tampered_attribute_does_not_decrypt():
    stored = _encrypted()
    tampered = stored[:-6] + ("A" if stored[-6] != "A" else "B") + stored[-5:]
    patch_kc, _ = _keycloak(attributes={"DANDI_API_KEY": [tampered]})
    with _secret(), patch_kc, pytest.raises(dandi_credentials.DandiKeyMissing):
        dandi_credentials.dandi_api_key()


def test_an_encrypted_attribute_without_the_accounts_secret_is_a_missing_key():
    patch_kc, _ = _keycloak(attributes={"DANDI_API_KEY": [_encrypted()]})
    with _secret(None), patch_kc, pytest.raises(dandi_credentials.DandiKeyMissing, match="api_user_password"):
        dandi_credentials.dandi_api_key()


def test_a_plain_key_still_in_the_attribute_is_used_with_a_warning_and_no_secret():
    patch_kc, _ = _keycloak(attributes={"DANDI_API_KEY": [KEY]})
    with _secret(None), patch_kc, mock.patch.object(dandi_credentials.logger, "warning") as warning:
        assert dandi_credentials.dandi_api_key() == KEY
    warning.assert_called_once()
    assert KEY not in str(warning.call_args)


def test_no_attribute_is_a_missing_key():
    patch_kc, _ = _keycloak(attributes={})
    with _secret(), patch_kc, pytest.raises(dandi_credentials.DandiKeyMissing, match="DANDI_API_KEY"):
        dandi_credentials.dandi_api_key()


def test_no_consortium_user_is_a_missing_key():
    patch_kc, _ = _keycloak(error=UserNotFound("maabcd-consortium"))
    with _secret(), patch_kc, pytest.raises(dandi_credentials.DandiKeyMissing):
        dandi_credentials.dandi_api_key()


def test_keycloak_down_is_unavailable():
    patch_kc, _ = _keycloak(error=ConnectionError("refused"))
    with _secret(), patch_kc, pytest.raises(dandi_credentials.DandiKeyUnavailable):
        dandi_credentials.dandi_api_key()


def test_the_check_command_tells_encrypted_from_plain_without_printing_the_key(capsys):
    for stored, code, says in ((_encrypted(), 0, "Encrypted"), (KEY, 1, "plain text")):
        patch_kc, _ = _keycloak(attributes={"DANDI_API_KEY": [stored]})
        with _secret(), patch_kc:
            assert dandi_credentials._main(["dandi_credentials", "check"]) == code
        out = capsys.readouterr()
        assert says in out.out
        assert KEY not in out.out + out.err


def test_the_encrypt_command_prints_what_decrypts_to_the_key(capsys):
    with _secret(), mock.patch("getpass.getpass", return_value=KEY + " "):
        assert dandi_credentials._main(["dandi_credentials", "encrypt"]) == 0
    stored = capsys.readouterr().out.strip()
    patch_kc, _ = _keycloak(attributes={"DANDI_API_KEY": [stored]})
    with _secret(), patch_kc:
        assert dandi_credentials.dandi_api_key() == KEY


# --- who may have OSB use it ----------------------------------------------------------------------

UPLOAD_BODY = {"instance": "ember-dandi", "dandiset_id": "000542", "filename": "f.zip", "size": 10, "dandi_etag": "e-1"}


def _call_get_upload_urls(claims, body):
    init = {"upload_id": "u", "parts": [{"part_number": 1, "upload_url": "https://s3/p1"}]}
    with mock.patch.object(dandi_controller, "keycloak_token_claims", return_value=claims), \
            mock.patch.object(dandi_controller.dandi_credentials, "dandi_api_key", return_value=KEY) as key, \
            mock.patch.object(dandi_controller.dandi_upload, "initialize_upload", return_value=init) as initialize:
        return dandi_controller.get_upload_urls(dict(body)), key, initialize


def test_a_token_issued_to_idp_gets_upload_urls_signed_with_the_consortium_key():
    response, key, initialize = _call_get_upload_urls({"sub": SUB, "azp": "maabcd"}, UPLOAD_BODY)
    key.assert_called_once_with()
    assert initialize.call_args.args[1] == KEY
    assert response.path.startswith(f"{SUB}/")


def test_an_older_client_naming_a_key_user_is_still_served_and_the_name_is_ignored():
    response, key, _ = _call_get_upload_urls({"sub": SUB, "azp": "maabcd"}, {**UPLOAD_BODY, "username": "someone-else"})
    key.assert_called_once_with()
    assert response.upload_id == "u"


@pytest.mark.parametrize("azp", ["web-client", None])
def test_a_token_not_issued_to_idp_is_refused_before_any_key_is_read(azp):
    (body, status), key, initialize = _call_get_upload_urls({"sub": SUB, "azp": azp}, UPLOAD_BODY)
    assert status == 403
    key.assert_not_called()
    initialize.assert_not_called()


def test_no_token_is_unauthenticated():
    (body, status), key, _ = _call_get_upload_urls(None, UPLOAD_BODY)
    assert status == 401
    key.assert_not_called()


def test_validate_upload_is_refused_too_for_a_token_not_issued_to_idp():
    body = {"instance": "ember-dandi", "dandiset_id": "000542", "path": f"{SUB}/x/f.zip",
            "blob_id": "11111111-2222-4333-8444-555555555555"}
    with mock.patch.object(dandi_controller, "keycloak_token_claims", return_value={"sub": SUB, "azp": "web-client"}), \
            mock.patch.object(dandi_controller.dandi_credentials, "dandi_api_key") as key:
        _, status = dandi_controller.validate_upload(body)
    assert status == 403
    key.assert_not_called()


# --- the request schemas accept what idp-arc sends, before and after it stopped naming a user -----

@pytest.fixture(scope="module")
def validator():
    with open(SPEC) as fh:
        spec = yaml.safe_load(fh)
    resolver = jsonschema.RefResolver("", spec)  # for `$ref: '#/components/schemas/...'`
    # The validator connexion checks request bodies with.
    return lambda name: Draft4RequestValidator(spec["components"]["schemas"][name], resolver=resolver)


@pytest.mark.parametrize("extra", [{}, {"username": "maabcd-consortium"}])
def test_the_upload_urls_request_validates_with_or_without_username(validator, extra):
    validator("DandiUploadUrlsRequest").validate({**UPLOAD_BODY, **extra})


@pytest.mark.parametrize("extra", [{}, {"username": "maabcd-consortium"}])
def test_the_validate_request_validates_with_or_without_username(validator, extra):
    validator("DandiValidateUploadRequest").validate({
        "instance": "ember-dandi", "dandiset_id": "000542", "path": f"{SUB}/x/f.zip",
        "upload_id": "11111111-2222-4333-8444-555555555555",
        "parts": [{"part_number": 1, "size": 10, "etag": "e"}], **extra,
    })
