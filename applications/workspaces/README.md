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
tests are skipped rather than failing.

## Deployment

### Database

The application keeps the database the Flask implementation created: the models
declare the legacy table names, so no data is moved. Before the new image serves
traffic on an existing deployment, run once:

```bash
python manage.py adopt_legacy_db
```

It gives the tag association tables the surrogate key Django needs and records
the initial migration without touching any existing table. Afterwards the
`run-migrations` init container (`manage.py locked_migrate --fake-initial`)
keeps the schema up to date on every rollout.

A fresh database needs none of this — `migrate` creates everything.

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

### Processes and images

The container runs nginx in front of uvicorn, supervised by supervisord
(`deploy/resources/`). nginx listens on the service port, serves the static and
uploaded files itself and proxies the rest to the application.

Workspace thumbnails and gallery images are stored under `MEDIA_ROOT` and served
from the application root at the path recorded in the database
(`workspaces/<id>/thumbnail.png`). The `workspaces-images` volume is mounted
inside `MEDIA_ROOT` so those paths keep resolving. Django can serve them too,
which is what happens when running the backend directly in development.
