#!/bin/bash
# Regenerate the API clients from the published contract (api/openapi.yaml).
#
# Run api/generate.sh first: the contract is exported from the backend code,
# not hand-written. The generator version is pinned because the checked-in
# clients were produced with it; changing it rewrites every generated file.
set -e

if [[ $(pwd) != */applications/workspaces/api ]]; then
	echo "Please run this script from the api directory"
	exit 1
fi

# Install OpenAPI Generator
npm install @openapitools/openapi-generator-cli -g

# Set OpenAPI Generator Version
openapi-generator-cli version-manager set 5.1.0

# Portal client
openapi-generator-cli generate -i openapi.yaml -g typescript-fetch \
	-o ../../osb-portal/src/apiclient/workspaces -c config.json

# Backoffice client
openapi-generator-cli generate -i openapi.yaml -g typescript-fetch \
	-o ../../backoffice/src/apiclient/workspaces -c config.json

# Python client used by the loader scripts in libraries/client
openapi-generator-cli generate -i openapi.yaml -g python \
	-o ../../../libraries/client/workspaces -c config-client.json
