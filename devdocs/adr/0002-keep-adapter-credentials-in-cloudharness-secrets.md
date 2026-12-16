# 0002. Keep adapter credentials in CloudHarness secrets, which a caller may override

- Status: accepted
- Date: 2026-12-16

## Context

The DANDI adapter signs uploads with a DANDI API key: the MAABCD consortium's key on
EMBER-DANDI, which never expires and can write to and publish every consortium dandiset. It
was kept in plain text, as the `DANDI_API_KEY` attribute of a Keycloak user (the user the
request named, so that each account could hold its own key). Anyone who can read Keycloak
could read it: realm administrators, the admin API, database dumps, backups and realm
exports. A client flagged this. PR #1077 ("Encrypt the DANDI key and limit `/dandi` uploads
to IDP") encrypted the attribute, in the Flask server, with a key derived from the accounts
secret `api_user_password`.

That server has since been replaced by the Django backend
(`applications/workspaces/backend`). Merging the PR there, the review asked for a credential
storage pattern any repository adapter can use. A first version kept the PR's approach:
Fernet tokens in Keycloak attributes, under a key derived from Django's `SECRET_KEY`. The
review then questioned keeping credentials in Keycloak at all. The encryption existed only
because Keycloak is not a secret store, and its root key sat in the same Kubernetes secret
as any other, so it protected only against people who could read Keycloak and not the
cluster. A request still needs to choose among several stored DANDI credentials (ADR 0003);
the review chose to keep each one as a pipeline secret rather than on a Keycloak user.

The review also asked that a caller be able to send its own credential, as a cookie, so
that OSB can read and write with the current user's rights when the frontend holds them.

Facts that constrain the choice:

- The GitHub adapter's credentials, `github-user` and `github-token`, are already
  CloudHarness secrets of the workspaces app, with null values that the Codefresh pipelines
  set from variables.
- CloudHarness >= 3.0 keeps a `""` secret "random static": it is generated on the first
  deploy, kept on every upgrade, and not exported to the pipelines. A secret nobody set
  therefore holds 20 random characters rather than nothing.
- The secrets are mounted into the pod as one volume, without `subPath`, and
  `cloudharness.utils.secrets.get_secret` reads the file on every call.
- The portal calls the workspaces API at `/proxy/workspaces/api`, on its own origin. The
  CloudHarness gatekeeper in front of the API (gogatekeeper, with its default
  `enable-authorization-header`) adds an `Authorization: Bearer` header to every request of
  a logged-in browser, so that header does not show who made a request. `SameSite`
  cookies are still sent on requests made by pages on other subdomains of the same
  domain, such as notebook servers.

## Decision

Each credential the deployment holds for a repository adapter is a workspaces CloudHarness
secret named `<adapter>-<name>` (`harness.secrets` in `deploy/values.yaml`), declared as an
`AdapterSecret` in the adapter's `secrets` and read on each use
(`backend/workspaces/services/osbrepository_adapters/adapter_secrets.py`). Their values are
null, and the dev and prod pipelines set them on every deploy from Codefresh variables:
`github-token` from `GITHUB_TOKEN`, and each stored DANDI credentials' key,
`dandi-api-key-<name>`, from `DANDI_API_KEY_<NAME>` (ADR 0003; `maabcd-consortium` in dev
and prod, declared in those environments' values files). `github-user` is dropped: GitHub
needs only the token, sent as `Authorization: Bearer`.

An adapter never chooses a credential. It takes an `auth_token` parameter, sends that
credential when it is given one, and sends no credentials otherwise. The API controllers
choose what to pass (`backend/workspaces/api/credentials.py`):

- **Reading a GitHub repository:** the caller's own token, from a `github-token` cookie,
  else the deployment's `github-token`.
- **Reading a DANDI repository:** nothing, so browsing is anonymous. A stored key would
  show every caller what its owner may see, and a caller's key may belong to another
  DANDI deployment than the archive browsed.
- **Uploading to DANDI:** the caller's own key, from a `dandi-api-key` cookie. Without one,
  the DANDI adapter signs with the stored credentials the request names, if they are lent
  to the caller's client (ADR 0003).

The controllers ignore a caller's cookies on a request that a browser marks, in its
`Sec-Fetch-Site` header, as made by a page of another origin (`cross-site` or `same-site`).
They read them for `same-origin`, `none` and clients that send no such header.

`python manage.py adapter_secrets list|check` lists the declared credentials and checks the
deployment's values. A secret may declare `verify` to be tried against its service; the
DANDI key's asks `GET /auth/token/` of the one DANDI deployment the key belongs to, as
dandi-cli does.

Django's `SECRET_KEY`, until now the CloudHarness template's public constant, becomes the
workspaces secret `django-secret-key` (`""`). It protects no adapter credential, but Django's
own signing, such as admin-site sessions, needs a real one.

## Consequences

- No adapter credential stays in Keycloak. The consortium's DANDI key must be set as each
  pipeline's `DANDI_API_KEY_MAABCD_CONSORTIUM` variable, and its attribute deleted from
  Keycloak. Whoever can read
  the namespace's secrets, or exec into the pod, can read it, as with every other OSB
  secret.
- Every adapter follows the same steps: declare the secret, add it to `harness.secrets`,
  read it. Adding stored DANDI credentials means a values change, a Codefresh variable and
  a deploy. There is no encryption key to protect or rotate, no Keycloak call per use, and
  a Keycloak outage no longer affects credentials.
- Rotating a credential means changing its Codefresh variable and deploying. A value
  patched into the Kubernetes secret reaches the running pod at the kubelet's next sync,
  without a restart, but the next deploy replaces it. Realm administrators can no longer
  change the key; it now takes pipeline access.
- A null secret that no pipeline sets (a local deploy) holds random characters. One whose
  Codefresh variable is undefined may hold the literal `${{...}}` (not verified against
  Codefresh), which OSB treats as unset. Either way, an upload signed with it gets a 503 with an error log naming the
  secret. For the random value, DANDI answers 401, and `check` reports that the key's
  DANDI deployment refuses it.
- A caller's credential lives only in its cookie; OSB stores none per user.
  - A cookie set by the frontend's JavaScript cannot be `HttpOnly`, so scripts on the
    portal's origin can read it, as they can the portal's `accessToken` cookie. It should
    be host-only, with `Path=/proxy/workspaces/api`, `Secure` and `SameSite=Strict`.
  - The `Sec-Fetch-Site` check protects only as far as browsers send the header, which
    every current one does. With an older browser, only the cookie's `SameSite=Strict`
    keeps it from other sites, and nothing keeps it from other OSB subdomains.
  - Content that only a caller's credential can read, such as a private GitHub
    repository, can be listed with it but not imported: the import runs without it (next
    point).
  - What an adapter reads with it may be saved in OSB (repository information, when a
    repository is created) and then shown under OSB's own access rules.
  - Work done outside the request, such as the Argo workflows that import resources into a
    workspace, never sees the cookie: it uses the deployment's value, or none.
- The first deploy replaces the public `SECRET_KEY`, so admin-site users sign in again once.

## Alternatives considered

- **Encrypted Keycloak attributes, under a key derived from `SECRET_KEY`** (the first
  version of this change). See the context: it added an encryption key, a command to
  encrypt values and a Keycloak dependency, but no protection against anyone who can read
  the cluster.
- **Derive the key from accounts' `api_user_password`** (PR #1077 as opened). This ties
  workspaces' credentials to another application's password, which changes for its own
  reasons.
- **Store the credentials in the workspaces database** (a Django model edited in the admin
  site). This would come with an admin UI, but it needs a migration, and the database is
  no better a secret store than Keycloak.
- **An external secret manager** (CloudHarness' 1Password or AWS managers). The managers
  framework is not in a CloudHarness release yet, and each manager needs an operator in the
  cluster. A manager-backed secret is mounted like any other, so adopting one later changes
  nothing in the adapters.
- **Set the DANDI key by hand in each namespace** (a `""` secret, which CloudHarness keeps
  across upgrades; the first version of this decision). It needs no pipeline change, but
  the value lives only in the cluster: a recreated namespace loses it, and the pipelines
  stop being where the deployment's credentials come from. The review asked for the
  pipeline instead.
- **Adapters read the caller's cookie themselves**, through a middleware that hands the
  request's cookies to them (an intermediate version of this change). Each adapter then
  chose between the caller's credential and the deployment's, which hid an access decision
  inside the adapters. The review asked that the controllers make it, and that an adapter
  only send what it is given.
- **The caller's credential in a header instead of a cookie.** A header is never sent
  automatically, but every generated client operation would need a new parameter, and
  requests the browser makes on its own could not carry it.
- **Read the cookies only on requests carrying an `Authorization` header.** The
  gatekeeper is set to add that header to the requests it forwards for a logged-in browser
  (gogatekeeper's `enable-authorization-header`, on by default and not overridden in OSB), so it would stop nothing.
