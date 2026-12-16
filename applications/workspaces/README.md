<p align="center">
<img src="http://www.opensourcebrain.org/images/osbcircle.png" alt="drawing" width="200"/>
</p>

# Workspaces manager backend

The workspace manager is the REST API behind the Open Source Brain platform: it
owns workspaces, their resources, the OSB repositories and the tags, and it
drives the Kubernetes volumes and Argo workflows that import data into a
workspace.

It is a Django application using [django-ninja](https://django-ninja.dev) for
the API, deployed inside a cloud-harness Kubernetes cluster. There is no
frontend in this application — the user interface is `applications/osb-portal`,
which reaches this API through `/proxy/workspaces`.

## Layout

```
api/          the published OpenAPI contract and the tooling that generates it
backend/      the Django application
  django_baseapp/   project settings, urls, asgi
  workspaces/       models, schemas, api routers, services
deploy/       helm values
tasks/        the images the import workflows run (github/dandi/figshare/biomodels/scan)
server/       the previous Flask implementation, kept as a reference
```

The API is defined in code (`backend/workspaces/api`) and the contract is
exported from it — see [api/README.md](api/README.md). A unit test compares the
exported contract against the one the Flask application published, so a change
that would break the generated clients fails the build.

## Develop

### Set up

Clone cloud-harness into the project root, then:

```bash
cd applications/workspaces
source dev-setup.sh
```

### Run against a cluster

The backend needs Keycloak and the database. Forward both from a namespace:

```bash
./port-forward.sh <NAMESPACE>
```

and map them in `/etc/hosts`:

```
127.0.0.1 accounts.<NAMESPACE> workspaces-postgres-host
```

`harness-deployment ... -n <NAMESPACE> -i workspaces` must have been run once so
that `deployment/helm/values.yaml` exists. Then start the server:

```bash
cd backend
ACCOUNTS_ADMIN_PASSWORD=metacell ACCOUNTS_ADMIN_USERNAME=admin \
CH_CURRENT_APP_NAME=workspaces CH_VALUES_PATH=../../../deployment/helm/values.yaml \
DJANGO_SETTINGS_MODULE=django_baseapp.settings KUBERNETES_SERVICE_HOST=a \
uvicorn --host 0.0.0.0 --port 8000 django_baseapp.asgi:application
```

`KUBERNETES_SERVICE_HOST` makes the app initialize the auth and event services
as it would in the cluster. With the backend on port 8000, `yarn start` in
`applications/osb-portal` serves a frontend against it.

Without a cluster the settings fall back to a local sqlite database in
`backend/persistent`, which is enough to run the tests.

### Tests

```bash
cd backend
python manage.py test workspaces
```

`test-requirements.txt` adds the packages a few tests need; without them those
tests are skipped rather than failing. The suite runs on sqlite by default and
passes on PostgreSQL as well (point `CH_VALUES_PATH` at an allvalues file whose
`workspaces` database is a PostgreSQL one).

#### Parity with the Flask application

`backend/workspaces/tests/v2dev` holds traffic recorded from the Flask
implementation deployed on v2dev, and replays it against this one:

| Recording | What it holds | Replayed by |
| --- | --- | --- |
| `browse.json` | the portal's browsing calls (lists, searches, user page, a public workspace), anonymous and as an administrator, plus edge cases | `test_v2dev_browse.py` |
| `lifecycle.json` | add a repository, create a workspace from it, import, add a resource by URL, open, delete, edit, thumbnail, clone, delete everything — with the Argo workflows each call submitted | `test_v2dev_lifecycle.py` |
| `repositories.json` | repository pages and lookups of the other providers | `test_v2dev_repositories.py` |
| `workflows.json` | a notebook run's workflow | `test_v2dev_notebook_run.py` |

The requests are the ones the portal sends (scraped from its traffic), the
database is seeded from the recorded answers, and the provider APIs (GitHub,
BioModels, DANDI) answer from the `*.yaml` files next to the recordings. Argo is
never called: the workflows the application builds are captured at submission
and compared with the recorded ones (`tests/workflows.py`).

Where the Django application answers differently on purpose, the replays say so
and check the new behaviour. Those are fixes of things that were broken on v2dev:

- anonymous `q=publicable=false` listed every private workspace;
- editing a workspace dropped its resources, editing a repository (500) and a
  resource (500) failed, adding a gallery image failed (500);
- the portal's "refresh resources" (`POST /workspace/{id}/import` with no
  origins) failed: Argo rejects the empty step group; it now submits the scan;
- BioModels repositories failed (500) on both URL forms;
- reading a missing resource or repository was a 500, now a 404; a missing tag
  was a 200 `{}`, now a 404;
- a clone lost its tags and pointed at a resource of the source workspace;
- importing into a workspace is limited to who may edit it;
- anyone could clone any workspace, private ones included (files and all):
  cloning now requires read access to the source (401 otherwise);
- anyone could register an "open" on a resource of any workspace: opening now
  requires read access to the workspace;
- a `user_id` in the body of `POST /workspace` and `POST /osbrepository` was
  stored as the owner, so a user could create objects in someone else's name:
  only an administrator may now (403 otherwise);
- any logged-in user could have OSB sign DANDI uploads with the key of whichever
  Keycloak user the body's `username` named: `username` now names stored
  credentials, used only for the Keycloak clients they are lent to (403 otherwise),
  and any other caller must send its own key.

To re-record (creates and deletes `osb-api-recording*` workspaces and a
repository on the target, as a realm administrator), then refresh the provider
answers the replays need:

```bash
cd backend
OSB_USERNAME=... OSB_PASSWORD=... python -m workspaces.tests.v2dev.record
OSB_RECORD_PROVIDERS=1 python manage.py test workspaces.tests.v2dev
```

## Deployment

### Database

The application keeps the database the Flask implementation created: the models
declare the legacy table names, so no data is moved. The `run-migrations` init
container (`manage.py locked_migrate --fake-initial`) adopts it on rollout, with
no manual step: under a PostgreSQL advisory lock it first gives the tag
association tables (`workspace_tag`, `osbrepository_tag`) the surrogate `id` key
Django needs, then records the initial migration without touching any other
table (`workspaces/legacy_schema.py`). Both steps are no-ops on every later
rollout, and on a fresh database, which `migrate` simply creates.

Without that key every request that loads tags fails with `column
workspace_tag.id does not exist` (the repository listing, a logged-in user's
workspace list, …). If a table stores the same (workspace or repository, tag)
link twice, the init container stops with an error naming the table, before
changing it, and the previous pods keep serving: delete the extra copies and
roll out again.

To adopt a database outside a deployment (e.g. a restored dump), run
`python manage.py adopt_legacy_db` (`--no-migrate` to only add the keys).

The tests of this path (`workspaces/tests/test_legacy_database.py`) rebuild the
legacy schema captured on osb2dev and need PostgreSQL; on SQLite they are
skipped. To run them, point the settings at a PostgreSQL server:

```bash
docker run -d --rm --name ws-test-pg -p 127.0.0.1:55432:5432 \
  -e POSTGRES_USER=workspace -e POSTGRES_PASSWORD=secret -e POSTGRES_DB=workspaces postgres:18
# an allvalues.yaml whose apps.workspaces.harness.database is
# {type: postgres, name: 127.0.0.1, user: workspace, pass: secret,
#  postgres: {initialdb: workspaces, ports: [{port: 55432}]}}
CH_CURRENT_APP_NAME=workspaces CH_VALUES_PATH=/path/to/allvalues.yaml \
  python manage.py test workspaces
```

`CH_CURRENT_APP_NAME` is required: without it the settings silently fall back
to SQLite.

### Access control

The application is deployed behind the cloud-harness gatekeeper
(`harness.secured: true`). The public parts of the API — listing workspaces and
repositories, reading a public workspace, tags, and the thumbnail images — are
white-listed in `deploy/values.yaml`; everything else requires a logged-in user,
and the API itself decides what that user may do. White-listed requests are
still proxied with the caller's token, which is how a logged-in user sees their
own private workspaces in the public listing.

A caller is authenticated either by an `Authorization: Bearer` header, which is
what the generated API clients send, or by the `kc-access` cookie the gatekeeper
sets for a logged-in browser. Both are accepted on every endpoint.

The Django admin (`/admin/`) is for OSB's administrators, the holders of the
`administrator` realm role: the gatekeeper lets only them through, and the admin
site (`workspaces/admin_site.py`) gives them superuser rights from their token,
with no separate Django login. Logging out of the admin logs out of Keycloak.

DANDI uploads (`/dandi/...`) are signed with the caller's own key when it sends
one, in the `dandi-api-key` cookie. Otherwise the request's `username` names stored
credentials among `adapters.dandi.uploads.credentials`, each lent only to the Keycloak
clients it lists and only for uploads to its own DANDI deployment
(`deploy/values-dev.yaml` and `values-prod.yaml` configure `maabcd-consortium`, lent to
IDP's client `maabcd`, for `ember-dandi`).

### Adapter credentials

The deployment's credentials for the repository adapters are workspaces secrets
named `<adapter>-<name>`, declared in each adapter's `secrets`
(`backend/workspaces/services/osbrepository_adapters/adapter_secrets.py`):
`github-token` in `deploy/values.yaml`, and one `dandi-api-key-<name>` per stored DANDI
credentials, in the values file of the environment that configures them.

- **Sources.** All are null: the dev and prod pipelines set them on every deploy from
  the Codefresh variable of the same name in upper case (`GITHUB_TOKEN`,
  `DANDI_API_KEY_MAABCD_CONSORTIUM`). Where nothing sets one, CloudHarness fills it
  with random characters.
- **Who chooses.** An adapter sends only the credential it is given, as `auth_token`,
  and none without it. The API controllers choose it (`backend/workspaces/api/credentials.py`).
  A caller may send its own `github-token` or `dandi-api-key` as a cookie of that name,
  to act with its own rights. The cookies are ignored on requests a browser marks as
  made by a page of another origin (`Sec-Fetch-Site`).

To check the credentials after a deploy:

```bash
kubectl --context <ctx> -n <ns> exec deploy/workspaces -- python manage.py adapter_secrets list
kubectl --context <ctx> -n <ns> exec deploy/workspaces -- python manage.py adapter_secrets check
```

`check` never prints a value. For the DANDI key, it also asks the key's own DANDI
deployment whether it accepts the key, which catches the random value of a key never
set.

### Processes and images

The container runs nginx in front of uvicorn, supervised by supervisord
(`deploy/resources/`). nginx listens on the service port, serves the static and
uploaded files itself and proxies the rest to the application.

Workspace thumbnails and gallery images are stored under `MEDIA_ROOT` and served
from the application root at the path recorded in the database
(`workspaces/<id>/thumbnail.png`). The `workspaces-images` volume is mounted
inside `MEDIA_ROOT` so those paths keep resolving. Django can serve them too,
which is what happens when running the backend directly in development.
