"""Flint adapter for pixie's generic BootstrapScreen.

Injects the Flint VERSION string and the mascot image so the splash screen
shows the correct branding without pixie knowing about flint internals.
"""
from __future__ import annotations

import os

from pixie.screens.bootstrap_screen import BootstrapScreen as _PixieBootstrapScreen, BOOTSTRAP_DURATION  # noqa: F401

_MASCOT_PATH = os.path.normpath(os.path.join(
    os.path.dirname(__file__), "..", "..", "assets", "images", "flint_mascot_pixeled.png"
))


def _load_mascot():
    try:
        from PIL import Image as _Image
        if os.path.exists(_MASCOT_PATH):
            img = _Image.open(_MASCOT_PATH).convert("RGBA")
            img.thumbnail((64, 64))
            return img
    except Exception:
        pass
    return None


class BootstrapScreen(_PixieBootstrapScreen):
    """BootstrapScreen pre-wired with the Flint version and mascot."""

    def __init__(self, missing_required, missing_optional):
        from flint.config import VERSION
        super().__init__(
            missing_required,
            missing_optional,
            version=VERSION,
            mascot=_load_mascot(),
        )
