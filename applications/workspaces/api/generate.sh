#!/bin/bash
# Export the OpenAPI contract from the django-ninja application.
#
# The raw export (openapi.json) is what the running application serves at
# /api/openapi.json; openapi.yaml is the published contract the API clients are
# generated from — see postprocess_spec.py for the differences.
#
# Run from applications/workspaces/api, in the environment dev-setup.sh created.
set -e

HERE="$(cd "$(dirname "$0")" && pwd)"
BACKEND="$HERE/../backend"

cd "$BACKEND"
CH_CURRENT_APP_NAME=${CH_CURRENT_APP_NAME:-workspaces} \
DJANGO_SETTINGS_MODULE=${DJANGO_SETTINGS_MODULE:-django_baseapp.settings} \
    python manage.py export_openapi_schema \
        --api workspaces.api.api \
        --output "$HERE/openapi.json" \
        --indent 2

cd "$HERE"
python postprocess_spec.py openapi.json openapi.yaml

echo
echo "Checking the exported contract against the legacy one..."
python check_spec_parity.py ../server/workspaces/openapi/openapi.yaml openapi.yaml
