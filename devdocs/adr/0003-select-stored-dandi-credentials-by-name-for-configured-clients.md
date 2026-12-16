# 0003. Select stored DANDI credentials by name, for the clients they are lent to

- Status: accepted
- Date: 2026-12-16

## Context

`POST /dandi/get_upload_urls` and `POST /dandi/validate_upload` let a client upload into a
dandiset without making the DANDI calls itself: OSB signs them, and the bytes go to S3
directly. IDP (idp-arc) is the client they were built for. It signs its users in through the
Keycloak client `maabcd`, which `applications/accounts/deploy/resources/realm.json` creates
when `idpArc.rootUrl` is set. It uploads into the MAABCD consortium's dandisets with the
consortium's key, which IDP's users do not hold.

Until this change, any logged-in OSB user could call the endpoints, and the request body's
`username` chose whose `DANDI_API_KEY` attribute OSB signed with. That let a client choose
among the DANDI credentials OSB held, one per Keycloak user, but any OSB user could upload
with any of them. PR #1077 restricted the endpoints to IDP and fixed the key user, both as
constants in the controller (`maabcd`, `maabcd-consortium`).

Merging it into the Django backend, the review asked for three things:

- No IDP-specific value stays in code; it belongs in configuration.
- A caller can send its own credential, so that OSB acts with the caller's rights when the
  frontend holds them (ADR 0002).
- A request can still say which of the stored credentials to use. A first version lent a
  single deployment key to configured clients, and the review rejected it: the IDP use
  case needs to name the consortium's credentials among several.

## Decision

Every upload needs a verified Keycloak token. The DANDI adapter
(`backend/workspaces/services/osbrepository_adapters/dandi/uploads.py`) signs it with one of
two kinds of key:

- **The caller's own**, the `dandi-api-key` cookie, which the API controller passes as
  `auth_token` (ADR 0002). The upload is the caller's, with its rights at DANDI, so any
  signed-in caller may make it, to any DANDI deployment. If DANDI refuses the key, the
  caller gets a 403. The cookie wins over `username`.
- **Otherwise stored credentials**, named by the request's `username`. The deployment
  configures them in `adapters.dandi.uploads.credentials`: each name lists the Keycloak
  clients (by the token's verified `azp`) whose users may sign with it, and the DANDI
  deployment its key belongs to. The key is the workspaces secret `dandi-api-key-<name>`,
  declared with a null value in the environment's values file, so that the pipeline sets
  it from the Codefresh variable `DANDI_API_KEY_<NAME>` (ADR 0002). Names are lowercase
  letters, digits and hyphens.
  - `username` is only ever looked up among the configured names, and only those lent to
    the caller's client count. Any other name gets a 403 before any secret is read; the
    response is the same whether the name is unknown or lent to another client.
  - The key is used only for uploads to its own DANDI deployment. Any other instance gets
    a 403.
  - A caller whose client may use exactly one set of credentials may leave `username` out.
    With several it gets a 400; with none, a 403.
  - If the key or its instance is missing, or DANDI refuses the key, the caller gets a 503
    and the error log names the secret.

The base `deploy/values.yaml` configures no credentials. `values-dev.yaml` and
`values-prod.yaml` configure `maabcd-consortium`, lent to `maabcd`, for `ember-dandi`.

## Consequences

- A token issued to the portal, or to any other OSB client, can no longer make OSB sign
  with stored credentials. Credentials are lent only to the clients listed under their name.
- A stored key is only ever sent to its own DANDI deployment, including by
  `manage.py adapter_secrets check`, which checks each one against its own deployment.
- No IDP name remains in code. Another partner opts in through configuration: a name, its
  clients and its instance, a secret declared next to them, a Codefresh variable and a
  deploy.
- IDP sends `username` set to the name of the credentials, `maabcd-consortium`, or leaves it
  out while `maabcd` is lent only those. What IDP sends today is to be confirmed with IDP: any
  other name now gets a 403. The contract keeps `username` optional and no longer marks it
  deprecated; the legacy parity baseline
  (`applications/workspaces/server/workspaces/openapi/openapi.yaml`) was changed to match,
  with a comment. This reverses an earlier note that IDP could stop sending it.
- An upload with the caller's own key is limited only by DANDI, which OSB merely relays.
  OSB still builds the asset path from the caller's id.
- Any user who can sign in to IDP can still upload into the consortium's dandisets.
  Limiting uploads to chosen users would need a check on a role assigned by hand, in
  addition to this one.
- Only verified tokens carry `sub` and `azp`. A caller recognised through the gatekeeper
  cookie alone is refused, even with its own key, and IDP's tokens must carry the
  `web-client` audience that `decode_token` requires. In the realm, a `maabcd` token gets it
  through the client's optional `{admin.role}-scope`, or through the `roles` scope's
  "audience resolve" mapper when the user holds `web-client` client roles. Open question:
  whether IDP's tokens carry it has not been checked against a real token, and must be
  checked before relying on this.

## Alternatives considered

- **Hardcode IDP's client and key user** (PR #1077 as opened). This ties the workspaces
  code to one partner, and the review rejected it.
- **`username` naming a Keycloak user whose attribute holds the key** (the code before PR
  #1077). Realm administrators could add credentials without a deploy, but the key would sit
  in Keycloak, readable by anyone who can read it, or would need an encryption layer of its
  own. The review chose pipeline secrets.
- **One deployment key, lent to configured clients** (the first version of this decision).
  A request could not choose among credentials, which the IDP use case needs.
- **Apply the client lists to uploads with the caller's own key too.** Nothing of OSB's is
  lent then, and the caller could make the same calls to DANDI directly, so the lists would
  only stop portal users from uploading with their own keys.
- **Gate on a realm role of the user instead of the client.** This would limit which users
  can upload, but every IDP user would need the role assigned by hand. It remains possible
  later, on top of the client check.
