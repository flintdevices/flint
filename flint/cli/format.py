from __future__ import annotations

import json


def format_event(event: dict, as_json: bool) -> str | None:
    """Return the string to print for one NDJSON event, or None to print nothing."""
    if as_json:
        return json.dumps(event)
    etype = event.get("type")
    if etype == "line":
        return event.get("text", "")
    if etype == "result":
        return json.dumps(event.get("data", {}))
    if etype == "error":
        return f"error: {event.get('error')}"
    return None
