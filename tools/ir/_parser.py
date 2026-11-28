"""Flipper .ir file parser and writer."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from tools.ir._encoders import encode_parsed, split_long_gaps, timings_to_bytes

_FIELDS = ("type", "protocol", "address", "command", "frequency", "duty_cycle")


def read_entries(path: Path) -> list[dict[str, str]]:
    """Raw ``.ir`` entries (one dict of strings per ``name:`` block), nothing encoded."""
    entries: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for line in path.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, _, val = line.partition(":")
        key, val = key.strip(), val.strip()
        if key == "name":
            if current:
                entries.append(current)
            current = {"name": val}
        elif key in _FIELDS or key == "data":
            current[key] = val
    if current:
        entries.append(current)
    return entries


def write_entries(path: Path, entries: list[dict[str, str]]) -> None:
    """Write entries as a Flipper ``IR signals file`` (atomic replace)."""
    lines = ["Filetype: IR signals file", "Version: 1"]
    for e in entries:
        lines.append("#")
        lines.append(f"name: {e['name']}")
        for key in ("type", "protocol", "address", "command", "frequency", "duty_cycle", "data"):
            if key in e:
                lines.append(f"{key}: {e[key]}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text("\n".join(lines) + "\n")
    tmp.replace(path)


def raw_entry(name: str, freq: int, duty: float | None, timings: list[int]) -> dict[str, str]:
    """A ``type: raw`` entry from alternating mark/space durations in µs."""
    return {
        "name": name,
        "type": "raw",
        "frequency": str(int(freq)),
        "duty_cycle": f"{duty if duty else 0.33:.6f}",
        "data": " ".join(str(int(t)) for t in timings),
    }


def entry_to_code(entry: dict[str, str]) -> dict[str, Any] | None:
    """Encode one entry to a sendable ``{name, freq, data, duty?, parts?}`` dict."""
    return _finalise(entry)


def parse_ir_file(path: Path) -> list[dict[str, Any]]:
    codes: list[dict[str, Any]] = []
    for entry in read_entries(path):
        code = _finalise(entry)
        if code:
            codes.append(code)
    return codes


def _finalise(c: dict[str, Any]) -> dict[str, Any] | None:
    if c.get("type") == "raw":
        try:
            timings = [int(x) for x in c["data"].split()]
        except (KeyError, ValueError):
            return None
        if not timings:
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
