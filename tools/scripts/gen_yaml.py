"""Offline helper: run `python tools/scripts/gen_yaml.py <binary>` to generate a YAML skeleton."""
from __future__ import annotations
import re
import subprocess
import sys
from pathlib import Path

import yaml

_INT_HINTS = re.compile(r"\b(count|num|port|timeout|ttl|hops|size|limit|max|min|retry|time|wait|n)\b", re.I)


def parse_help(help_text: str) -> list[dict]:
    """Extract flag/param info from --help text. Returns list of param dicts."""
    params = []
    pattern = re.compile(
        r"^\s*-\w(?:,\s*--\w[\w-]*)?\s+"
        r"[<\[]?(\w+)[>\]]?"
        r"\s+(.*)",
        re.MULTILINE,
    )
    seen: set[str] = set()
    for m in pattern.finditer(help_text):
        key = m.group(1).lower()
        desc = m.group(2).strip()
        if key in seen or key in ("help", "version"):
            continue
        seen.add(key)
        ptype = "int" if _INT_HINTS.search(key) else "string"
        params.append({
            "key": key,
            "label": key.capitalize(),
            "type": ptype,
            "default": 1 if ptype == "int" else "",
            "description": desc,
        })
    return params


def build_yaml(binary: str, name: str, category: str, params: list[dict]) -> dict:
    args_order = [p["key"] for p in params]
    return {
        "name": name,
        "category": category,
        "binary": binary,
        "args_order": args_order,
        "params": {
            p["key"]: {
                "label": p["label"],
                "type": p["type"],
                "default": p["default"],
            }
            for p in params
        },
    }


def main(binary: str) -> None:
    try:
        result = subprocess.run([binary, "--help"], capture_output=True, text=True, timeout=5)
        help_text = result.stdout or result.stderr
    except FileNotFoundError:
        print(f"error: binary '{binary}' not found in PATH", file=sys.stderr)
        sys.exit(1)

    name = binary.capitalize()
    params = parse_help(help_text)
    if not params:
        print("warning: no flags detected in --help output", file=sys.stderr)

    data = build_yaml(binary, name, "Network", params)

    out_path = Path(f"tools/net/{binary}.yaml")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    raw = yaml.dump(data, default_flow_style=False, sort_keys=False)
    raw = raw.replace("args_order:", "args_order:  # TODO: review order and add flag prefixes")
    out_path.write_text(raw)
    print(f"written: {out_path}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python tools/scripts/gen_yaml.py <binary>")
        sys.exit(1)
    main(sys.argv[1])
