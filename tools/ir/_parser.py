"""Flipper .ir file parser."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from tools.ir._encoders import encode_parsed, split_long_gaps, timings_to_bytes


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
        entry: dict[str, Any] = {
            "name": c.get("name", "?"),
            "freq": freq,
            "data": timings_to_bytes(timings),   # clamped to uint16; see "parts" for exact gaps
        }
        try:
            duty = float(c["duty_cycle"])
            if 0.0 < duty < 1.0:
                entry["duty"] = duty
        except (KeyError, ValueError):
            pass
        parts = split_long_gaps(timings)
        if parts is not None:
            entry["parts"] = parts
        return entry
    if c.get("type") == "parsed":
        return encode_parsed(c)
    return None
