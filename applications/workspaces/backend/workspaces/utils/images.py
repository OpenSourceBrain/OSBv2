"""Storage of workspace thumbnails and gallery images.

Files live under ``MEDIA_ROOT`` in ``<dirname>/<id>/`` and the database stores
the relative path, so the paths written by the Flask app keep resolving.
"""

import mimetypes
import os
import shutil
from pathlib import Path

from django.conf import settings

from cloudharness import log as logger

WORKSPACES_DIR = "workspaces"
REPOSITORY_DIR = "repositories"


def save_image(instance_id, image, dirname, filename_base=None) -> str:
    """Store an uploaded image and return its path relative to ``MEDIA_ROOT``."""
    ext = mimetypes.guess_extension(image.content_type or "") or ""
    folder = os.path.join(dirname, f"{instance_id}")
    Path(os.path.join(settings.MEDIA_ROOT, folder)).mkdir(parents=True, exist_ok=True)

    filename = image.name if filename_base is None else f"{filename_base}{ext}"
    relative_path = os.path.join(folder, filename)

    with open(os.path.join(settings.MEDIA_ROOT, relative_path), "wb") as destination:
        for chunk in image.chunks():
            destination.write(chunk)

    return relative_path


def delete_image(relative_path):
    if not relative_path:
        return
    try:
        os.remove(os.path.join(settings.MEDIA_ROOT, relative_path))
    except Exception:
        logger.info(f"Failed removing image {relative_path} from filesystem.")


def delete_folder(instance_id, dirname=WORKSPACES_DIR):
    folder = os.path.join(settings.MEDIA_ROOT, dirname, f"{instance_id}")
    if os.path.exists(folder):
        try:
            shutil.rmtree(folder)
        except Exception:
            logger.warning(f"Failed removing folder {folder}", exc_info=True)
