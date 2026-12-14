"""``secure_filename``, as werkzeug 2.2 implements it.

The DANDI asset path is built from the caller's id and this sanitized file name,
and its ownership check relies on the result never containing a ``/``. Vendored
rather than imported so the Django image does not need werkzeug.

Copyright 2007 Pallets, BSD-3-Clause (https://github.com/pallets/werkzeug).
"""

import os
import re
import unicodedata

_filename_ascii_strip_re = re.compile(r"[^A-Za-z0-9_.-]")
_windows_device_files = (
    "CON", "AUX", "COM1", "COM2", "COM3", "COM4", "LPT1", "LPT2", "LPT3", "PRN", "NUL",
)


def secure_filename(filename: str) -> str:
    """Return an ASCII-only file name safe to join onto a path; possibly empty.

    >>> secure_filename("My cool movie.mov")
    'My_cool_movie.mov'
    >>> secure_filename("../../../etc/passwd")
    'etc_passwd'
    """
    filename = unicodedata.normalize("NFKD", filename)
    filename = filename.encode("ascii", "ignore").decode("ascii")

    for sep in os.sep, os.path.altsep:
        if sep:
            filename = filename.replace(sep, " ")
    filename = str(_filename_ascii_strip_re.sub("", "_".join(filename.split()))).strip("._")

    # On Windows a couple of special file names exist in every folder.
    if os.name == "nt" and filename and filename.split(".")[0].upper() in _windows_device_files:
        filename = f"_{filename}"

    return filename
