"""The DANDI adapter: everything OSB does with a DANDI deployment.

- ``adapter``: browse a dandiset of the public archive and import its assets into a workspace (``DandiAdapter``).
- ``uploads``: upload into a dandiset, signed with the caller's own key or with the stored credentials the
  request names, for the clients they are lent to (``POST /dandi/get_upload_urls`` and
  ``POST /dandi/validate_upload``).
- ``client``: the DANDI API calls the uploads make.
- ``filenames``: the file-name sanitizing the upload asset paths rely on.

Its settings are ``adapters.dandi`` in the workspaces values.yaml, and the stored credentials' keys the
workspaces secrets ``dandi-api-key-<name>``.
"""

from .adapter import DandiAdapter, DandiException

__all__ = ["DandiAdapter", "DandiException"]
