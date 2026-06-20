from __future__ import annotations

from pathlib import Path

_MASCOT_PATH = Path(__file__).parent.parent / "assets" / "images" / "flint_mascot_pixeled.png"


def load_mascot(max_size: int = 48):
    """Load the flint mascot image, returning None if not found or on error."""
    try:
        from PIL import Image
        if _MASCOT_PATH.exists():
            img = Image.open(_MASCOT_PATH).convert("RGBA")
            img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
            return img
    except Exception:
        pass
    return None
