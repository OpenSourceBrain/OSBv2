"""
ASGI config for the MNP Checkout project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/3.2/howto/deployment/asgi/
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "django_baseapp.settings")

application = get_asgi_application()

# error reporting, configured from the app's values.yaml
from workspaces.sentry import init_sentry  # noqa E402

init_sentry()

# init the auth service
from cloudharness_django.services import init_services  # noqa E402

init_services()

# start the kafka event listener
from cloudharness_django.services.events import init_listener  # noqa E402

init_listener()

# start the listener consuming the results of the workspace scan jobs
from workspaces.services.events import init_listener as init_workspace_listener  # noqa E402

init_workspace_listener()
