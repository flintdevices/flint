"""Flipper .ir file parser."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from tools.ir._encoders import encode_parsed, timings_to_bytes


def parse_ir_file(path: Path) -> list[dict[str, Any]]:
    codes: list[dict[str, Any]] = []
    current: dict[str, Any] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        key = key.strip()
        val = val.strip()
        if key == "name":
            if current:
                entry = _finalise(current)
                if entry:
                    codes.append(entry)
            current = {"name": val}
        elif key in ("type", "protocol", "address", "command", "frequency", "duty_cycle"):
            current[key] = val
        elif key == "data":
            current["data"] = val
    if current:
        entry = _finalise(current)
        if entry:
            codes.append(entry)
    return codes


def _finalise(c: dict[str, Any]) -> dict[str, Any] | None:
    if c.get("type") == "raw":
        try:
            timings = [int(x) for x in c["data"].split()]
        except (KeyError, ValueError):
            return None
        freq = int(float(c.get("frequency", "38000")))
        return {"name": c.get("name", "?"), "freq": freq, "data": timings_to_bytes(timings)}
    if c.get("type") == "parsed":
        return encode_parsed(c)
    return None
