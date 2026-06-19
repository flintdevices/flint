"""PIL image helpers for tools that need image loading/compositing.

Exposed here so tools/ code does not import PIL directly (draw-guard rule).
All PIL usage is isolated to this module.
"""
from __future__ import annotations

import io
from typing import Any


def load_rgba(path: str, size: int | None = None) -> Any | None:
    """Load image file as RGBA, optionally resize to (size x size) with Lanczos."""
    try:
        from PIL import Image
        img = Image.open(path).convert("RGBA")
        if size is not None:
            img = img.resize((size, size), Image.Resampling.LANCZOS)
        return img
    except Exception:
        return None


def jpeg_to_rgb(data: bytes) -> Any:
    """Decode JPEG/image bytes to an RGB PIL Image."""
    from PIL import Image
    return Image.open(io.BytesIO(data)).convert("RGB")


def resize_nearest(img: Any, size: tuple[int, int]) -> Any:
    """Resize image using NEAREST resampling (pixel-exact)."""
    from PIL import Image
    return img.resize(size, Image.Resampling.NEAREST)


def resize_bilinear(img: Any, size: tuple[int, int]) -> Any:
    """Resize image using BILINEAR resampling."""
    from PIL import Image
    return img.resize(size, Image.Resampling.BILINEAR)
