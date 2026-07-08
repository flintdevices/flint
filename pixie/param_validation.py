from __future__ import annotations

from pixie.screens.form_screen_base import FormRow


def validate_params(params: list[FormRow], values: dict) -> str | None:
    """Return the key of the first invalid field, or None if all values are valid."""
    for p in params:
        val = values.get(p.key)
        if p.required and val in (None, ""):
            return p.key
        if p.type in ("enum", "iface") and p.choices and val not in p.choices:
            return p.key
    return None
