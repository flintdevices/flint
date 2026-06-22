from __future__ import annotations

import threading
from typing import Any

from pixie.key_hints import render_key_hints as _pixie_render_key_hints, HINT_H

__all__ = ["render_key_hints", "HINT_H", "set_extra_hints", "clear_extra_hints"]

_local = threading.local()

_F1_HINT = ("F1", "Help")


def set_extra_hints(hints: list[tuple[str, str]]) -> None:
    """Append extra hints to every render_key_hints call on this thread."""
    _local.extra = hints


def clear_extra_hints() -> None:
    _local.extra = []


def render_key_hints(
    draw: Any,
    img: Any,
    hints: list[tuple[str, str]],
    **kwargs: Any,
) -> None:
    extra: list[tuple[str, str]] = getattr(_local, "extra", [])
    if extra:
        existing_keys = {h[0] for h in hints}
        to_add = [h for h in extra if h[0] not in existing_keys]
        if to_add:
            hints = list(hints) + to_add
    _pixie_render_key_hints(draw, img, hints, **kwargs)
