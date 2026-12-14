"""Kafka consumer that keeps workspace resources in sync with the volume.

The ``workspaces-scan-workspace`` task walks the workspace volume after every
import and publishes what it found on this queue.
"""

from cloudharness import log
from cloudharness.events.client import EventClient

from workspaces.services.workflow_service import UPDATE_WORKSPACES_RESOURCE_QUEUE

CONSUMER_GROUP = "workspaces"

_consumer_clients = []


def update_workspace_resources(event_client=None, app=None, message=None, **kwargs):
    from django.db import close_old_connections

    from workspaces.services import workspace_resource_service

    log.info(f"Got message: {message}")
    close_old_connections()
    workspace_id = message["workspace_id"]
    # Strip the pvc mount point from the paths.
    resources = [
        resource.replace("/project_download/", "") for resource in message["resources"]
    ]
    workspace_resource_service.sync_resources(workspace_id, resources)


def init_listener():
    """Start consuming scan results.

    Called from the ASGI entry point so the consumer does not start during
    management commands such as ``migrate`` or ``collectstatic``.
    """
    if _consumer_clients:
        return
    try:
        log.info("Starting Kafka consumer threads")
        client = EventClient(UPDATE_WORKSPACES_RESOURCE_QUEUE)
        client.async_consume(
            app=None, group_id=CONSUMER_GROUP, handler=update_workspace_resources
        )
        _consumer_clients.append(client)
    except Exception:
        log.error("Could not start the workspace resources listener", exc_info=True)


def stop_listener():
    for client in _consumer_clients:
        try:
            client.close()
        except Exception:
            log.warning("Could not close Kafka consumer", exc_info=True)
    _consumer_clients.clear()
