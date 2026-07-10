"""Single source of truth for privileged, packaging-installed helpers.

The .deb postinst installs setuid wrappers and NOPASSWD scripts under
HELPER_DIR. The real HAL invokes them by absolute path. Keep this constant in
sync with packaging/postinst — it is the one contract point between the
installer and the HAL adapter.
"""
from __future__ import annotations

HELPER_DIR = "/usr/lib/flint/helpers"


def helper(name: str) -> str:
    """Absolute path to a packaging-installed helper binary/script."""
    return f"{HELPER_DIR}/{name}"
