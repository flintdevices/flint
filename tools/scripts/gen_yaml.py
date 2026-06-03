"""
Advanced CLI help -> YAML + ShellTool stub generator

Usage:
    python tools/scripts/gen_yaml.py nmap

Generates:
    tools/<category>/shell_tools/<binary>.yaml
    tools/<category>/shell_tools/<binary>.py   (ShellTool stub)

Goals:
- Parse complex help outputs (nmap, ffmpeg, tcpdump, etc.)
- Detect:
    - flags
    - aliases
    - value placeholders
    - booleans
    - enums/ranges
    - repeatable flags
    - categories/sections
    - inline params (-T<0-5>)
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

# ---------------------------------------------------------
# Heuristics
# ---------------------------------------------------------

INT_HINTS = re.compile(
    r"\b("
    r"count|num|port|timeout|ttl|hops|size|limit|max|min|retry|"
    r"time|wait|rate|parallel|group|tries|mtu|level|intensity"
    r")\b",
    re.I,
)

TIME_HINTS = re.compile(
    r"\b(time|timeout|delay|rtt|wait)\b",
    re.I,
)

FILE_HINTS = re.compile(
    r"\b(file|filename|path|dirname|output|input)\b",
    re.I,
)

# ---------------------------------------------------------
# Regex patterns
# ---------------------------------------------------------

SECTION_RE = re.compile(r"^([A-Z][A-Z0-9/\-\s]+):$")

# Matches long-only options: --foo, --foo <val>, --foo=<val>
LONG_ONLY_RE = re.compile(
    r"^\s*(--[a-zA-Z0-9][\w\-]*)(?:[= ]([<\[][^>\]]+[>\]]))?(?:\s+(.*))?$"
)

# Matches short flag line: -x, -x/--long, -x,--long, -x/-y/-z ...
# The alias separator consumes optional '--' so "-F, --filename" is captured correctly.
SHORT_FLAG_RE = re.compile(
    r"""
    ^
    \s*
    (?P<flags>
        -\w                               # mandatory short flag start
        [^\s,;]*                          # rest of first flag token (e.g. /sT/sA, <inline>)
        (?:
            (?:\s*[,/;]\s*-?-?|\s+--?)   # alias separator: comma/slash/semicolon (consuming optional --), or ' --'
            [a-zA-Z0-9][\w\-]*
            (?:[= ]?[<\[][^>\]]*[>\]])?
        )*
    )
    (?P<rest>[:\s].*)?
    $
    """,
    re.VERBOSE,
)

PLACEHOLDER_RE = re.compile(r"[<\[]([^>\]]+)[>\]]")

# Inline value attached to flag: -T<0-5>  ->  -T <0-5>
# Only expand when the bracket content looks like a value (not an optional flag cluster like /PA/PU)
INLINE_VALUE_RE = re.compile(r"(-[a-zA-Z])(<[^>]+>|\[(?![A-Z/]{2})[^\]]+\])")

# Space-separated value name: "-c count  description" or "-F FILE  desc"
# Requires at least 2 trailing spaces after the placeholder (separating it from the description).
# This prevents "-4   use IPv4" from treating "use" as a placeholder.
SPACE_VALUE_RE = re.compile(r"^(-\w)\s{1,4}([a-zA-Z][a-zA-Z0-9_]+)\s{2,}")

# Range inside a placeholder or desc: 0-5, 0..5
RANGE_RE = re.compile(r"(\d+)\s*[-–.]{1,2}\s*(\d+)")

# ---------------------------------------------------------
# Flag splitting
# ---------------------------------------------------------

def split_flags(raw: str) -> list[str]:
    """
    Split a raw flags string like '-sS/sT/sA' or '-g,--source-port' into
    individual canonical flags, ensuring each short flag has its '-' prefix.
    """
    # Normalise semicolons to commas
    raw = raw.replace(";", ",")
    # Remove inline placeholders before splitting
    raw = re.sub(r"[<\[][^>\]]*[>\]]", "", raw)
    # Strip trailing colon (nmap uses "-sL: description" format)
    raw = raw.rstrip(":")

    parts = re.split(r"\s*,\s*|\s*/\s*", raw)

    cleaned: list[str] = []
    for p in parts:
        p = p.strip().rstrip(":").rstrip("-")
        if not p:
            continue
        # Long flags already have '--'
        if p.startswith("--"):
            cleaned.append(p)
            continue
        # Single '-' prefix — keep only valid flag chars
        if p.startswith("-"):
            # Strip any trailing non-flag chars like brackets
            p = re.sub(r"[\[\(].*", "", p).rstrip()
            if p and p != "-":
                cleaned.append(p)
            continue
        # Bare token that should be a short flag (came from a / split like sT from -sS/sT)
        if re.match(r"^[a-zA-Z]\w*$", p):
            cleaned.append(f"-{p}")

    return cleaned

# ---------------------------------------------------------
# Type inference
# ---------------------------------------------------------

def infer_type(flags: list[str], placeholder: str, desc: str) -> str:
    text = f"{' '.join(flags)} {placeholder} {desc}".lower()

    if FILE_HINTS.search(text):
        return "file"

    if TIME_HINTS.search(text):
        return "duration"

    if INT_HINTS.search(text):
        return "int"

    if any(x in text for x in ["ip", "host", "target", "address", "decoy", "destination", "dest", "server", "domain"]):
        return "host"

    if any(x in text for x in ["port", "ports", "portnum", "portlist"]):
        return "port_range"

    if any(x in text for x in ["url", "uri", "proxy"]):
        return "url"

    return "string"

# ---------------------------------------------------------
# Parse a single option line -> dict or None
# ---------------------------------------------------------

def parse_line(
    line: str,
    section: str,
) -> list[dict[str, Any]]:
    """
    Returns a list of param dicts extracted from one help line.
    Most lines produce one entry; multi-flag boolean lines (like -sS/sT/sA)
    produce one entry per unique flag when there is no placeholder.
    """
    line = line.rstrip()

    # ------------------------------------------------------------------
    # Expand inline value: -T<0-5> -> -T <0-5>
    # ------------------------------------------------------------------
    line = INLINE_VALUE_RE.sub(lambda m: f"{m.group(1)} {m.group(2)}", line)

    # ------------------------------------------------------------------
    # Try long-only first: --foo, --foo <val>
    # ------------------------------------------------------------------
    lo = LONG_ONLY_RE.match(line)
    if lo:
        flag = lo.group(1)
        inline_ph = lo.group(2)   # e.g. <val>
        desc = (lo.group(3) or "").strip()

        placeholders = []
        if inline_ph:
            placeholders = PLACEHOLDER_RE.findall(inline_ph)
        if not placeholders:
            placeholders = PLACEHOLDER_RE.findall(desc)

        flags = [flag]
        return _build_params(flags, placeholders, desc, section)

    # ------------------------------------------------------------------
    # Try short flag line
    # ------------------------------------------------------------------
    m = SHORT_FLAG_RE.match(line)
    if not m:
        return []

    raw_flags = m.group("flags")
    rest = (m.group("rest") or "").strip()
    # Strip leading colon that nmap uses as flag/desc separator
    desc = re.sub(r"^:\s*", "", rest).strip()

    flags = split_flags(raw_flags)
    if not flags:
        return []

    # Placeholders in the raw flags cluster (e.g. -iL <file>)
    placeholders = PLACEHOLDER_RE.findall(raw_flags)

    # Bare UPPERCASE word at start of rest: "-F, --filename FILE  desc" -> FILE
    # rest is already stripped, so no leading whitespace to skip.
    if not placeholders:
        rest_upper = re.match(r"^([A-Z][A-Z0-9_]+)\s", rest)
        if rest_upper:
            placeholders = [rest_upper.group(1)]
            desc = re.sub(r"^[A-Z][A-Z0-9_]+\s+", "", rest).strip().lstrip(":").strip()

    # Fallback: space-separated bare name after single short flag: "-c count  desc"
    if not placeholders and len(flags) == 1:
        space_m = SPACE_VALUE_RE.match(line.strip())
        if space_m:
            placeholders = [space_m.group(2)]

    # Fallback: placeholders at the start of desc (e.g. "-b <FTP relay host>: desc")
    if not placeholders:
        ph_in_desc = PLACEHOLDER_RE.findall(desc)
        if ph_in_desc:
            placeholders = ph_in_desc
            # Remove the placeholder(s) from the beginning of desc
            desc = PLACEHOLDER_RE.sub("", desc, count=len(ph_in_desc)).strip().lstrip(":").strip()

    return _build_params(flags, placeholders, desc, section)


def _make_key(placeholder: str, flags: list[str]) -> str:
    """Derive a stable key from the placeholder, fallback to longest flag."""
    if placeholder:
        key = placeholder.lower().replace(" ", "_").replace("-", "_")
        # Sanitise: keep only word chars and underscores
        key = re.sub(r"[^\w]", "_", key)
        key = re.sub(r"_+", "_", key).strip("_")
        # Keys must not start with a digit
        if key and key[0].isdigit():
            preferred = next((f for f in flags if f.startswith("--")), flags[0])
            flag_key = preferred.lstrip("-").replace("-", "_")
            return flag_key
        return key
    # Prefer long flag
    preferred = next((f for f in flags if f.startswith("--")), flags[0])
    return preferred.lstrip("-").replace("-", "_")


def _build_params(
    flags: list[str],
    placeholders: list[str],
    desc: str,
    section: str,
) -> list[dict[str, Any]]:
    if not placeholders:
        # Boolean flags.
        # If all flags on this line are aliases for the same option (mix of short + long),
        # collapse them into one entry keyed by the long flag (or first flag).
        # Exception: nmap-style scan-type groups like -sS/-sT/-sA have no long alias,
        # each gets its own entry.
        has_long = any(f.startswith("--") for f in flags)
        if has_long or len(flags) == 1:
            preferred = next((f for f in flags if f.startswith("--")), flags[0])
            key = preferred.lstrip("-").replace("-", "_")
            return [{
                "key": key,
                "flags": flags,
                "type": "bool",
                "default": False,
                "section": section,
                "description": desc,
            }]
        # Multiple short-only flags (e.g. -sS/-sT/-sA) — one entry per flag
        results = []
        for flag in flags:
            key = flag.lstrip("-").replace("-", "_")
            results.append({
                "key": key,
                "flags": [flag],
                "type": "bool",
                "default": False,
                "section": section,
                "description": desc,
            })
        return results

    placeholder = placeholders[0]
    key = _make_key(placeholder, flags)

    ptype = infer_type(flags, placeholder, desc)

    param: dict[str, Any] = {
        "key": key,
        "flags": flags,
        "type": ptype,
        "section": section,
        "description": desc,
    }

    # Range detection — from placeholder or desc
    range_src = f"{placeholder} {desc}"
    rm = RANGE_RE.search(range_src)
    if rm:
        param["min"] = int(rm.group(1))
        param["max"] = int(rm.group(2))
        if ptype not in ("int", "duration"):
            param["type"] = "int"
            ptype = "int"

    param["default"] = 0 if ptype == "int" else (False if ptype == "bool" else "")

    return [param]

# ---------------------------------------------------------
# Parse Usage: line for positional arguments
# ---------------------------------------------------------

# Tokens that describe syntax structure, not real arguments
_POSITIONAL_JUNK = frozenset({
    "option", "options", "flag", "flags", "arg", "args",
    "argument", "arguments", "command", "cmd", "type", "mode",
    "scan", "scantype", "scantypes",
})

# Regex to find Usage: lines (and indented continuations)
_USAGE_LINE_RE = re.compile(r"^[Uu]sage:\s*(.+)$")
_USAGE_CONT_RE = re.compile(r"^\s{2,}(\S.+)$")

# Tokens in a Usage line that are positionals (not flags starting with -)
_POSITIONAL_TOKEN_RE = re.compile(
    r"""
    (?:
        <([^>]+)>           # <required>
        | \{([^}]+)\}       # {required}
        | \[([^\]]+)\]      # [optional]
        | ([A-Z][A-Z0-9_]*(?:\.\.\.)?)  # UPPERCASE bare (e.g. OBJECT...)
    )
    """,
    re.VERBOSE,
)


def _normalize_positional_key(raw: str) -> str:
    """Strip delimiters and ... from a raw positional token name."""
    name = raw.rstrip(".").strip()
    # Remove @ prefix (dig uses @server)
    name = name.lstrip("@")
    # Replace spaces and hyphens with underscores
    name = re.sub(r"[\s\-]+", "_", name)
    # Strip anything that's not word chars
    name = re.sub(r"[^\w]", "_", name)
    name = re.sub(r"_+", "_", name).strip("_")
    return name.lower()


def parse_usage(help_text: str, binary: str) -> list[dict[str, Any]]:
    """Extract positional arguments from Usage: lines in help text.

    Returns a list of dicts with: key, type, required, flags (always []).
    Positionals that match generic syntax tokens (OPTION, FLAG, etc.) are filtered.
    Duplicates across multiple Usage: lines are collapsed to one entry.
    """
    usage_lines: list[str] = []
    lines = help_text.splitlines()
    in_usage = False

    for line in lines:
        m = _USAGE_LINE_RE.match(line)
        if m:
            usage_lines.append(m.group(1))
            in_usage = True
            continue
        if in_usage:
            cont = _USAGE_CONT_RE.match(line)
            # Only treat as a continuation if the indented line starts with the
            # binary name (e.g. curl multi-form usage), not flag lines or
            # wrapped option lists.
            # Accept continuation if the line repeats the binary name (curl-style)
            # or is tab-indented (nc-style wrapped usage), but not flag option lines.
            is_binary_repeat = re.match(rf"^\s*{re.escape(binary)}\b", line)
            is_tab_wrapped = line.startswith("\t") and not re.match(r"^\s*-\w", line)
            if cont and (is_binary_repeat or is_tab_wrapped):
                usage_lines.append(cont.group(1))
            else:
                in_usage = False

    seen_keys: set[str] = set()
    result: list[dict[str, Any]] = []

    for usage in usage_lines:
        # Remove the binary name at the start of the usage line
        usage = re.sub(r"^\S+\s*", "", usage, count=1)

        for m in _POSITIONAL_TOKEN_RE.finditer(usage):
            angle, curly, square, upper = m.groups()

            if angle is not None:
                raw, required = angle, True
            elif curly is not None:
                raw, required = curly, True
            elif square is not None:
                raw, required = square, False
            else:
                raw, required = upper, True

            # Strip repeatable marker
            raw = raw.rstrip(".")

            # Skip @server-style tokens (DNS server selectors, not positional args)
            if raw.lstrip().startswith("@"):
                continue

            # For required tokens with spaces (e.g. "target specification"), join with _
            # For optional/alternatives, take the first word only
            if " " in raw and required:
                raw_clean = raw
            else:
                raw_clean = re.split(r"[\s/|]", raw)[0]

            key = _normalize_positional_key(raw_clean)

            if not key:
                continue

            # Filter single-character tokens
            if len(key) == 1:
                continue

            # Filter generic syntax tokens
            if key in _POSITIONAL_JUNK:
                continue

            # Filter purely numeric keys or keys starting with a digit
            if key[0].isdigit():
                continue

            # Filter flag clusters: look like condensed option strings
            # (no vowels, or repeated consecutive chars, or mixed digits+letters
            # at the start — e.g. "46cdf" or "hklnn")
            if re.match(r"^[a-z]*[0-9][a-z0-9]*$", key) and len(key) > 3:
                continue

            if key in seen_keys:
                continue

            seen_keys.add(key)
            ptype = infer_type([], key, "")
            result.append({
                "key": key,
                "type": ptype,
                "required": required,
                "flags": [],
                "default": 0 if ptype == "int" else "",
                "section": "General",
                "description": "",
            })

    return result


# ---------------------------------------------------------
# Parse full help text
# ---------------------------------------------------------

# Junk flags that every CLI has but don't belong in the tool UI
_JUNK_FLAGS = frozenset({
    "--help", "-h", "--version", "--verbose", "--quiet", "--debug",
    "-?", "help", "version",
})

# Keys that are too generic or collision-prone to be useful
_JUNK_KEYS = frozenset({"h", "help", "version", "verbose", "quiet", "debug"})


def _is_junk(entry: dict[str, Any]) -> bool:
    flags = entry.get("flags", [])
    if any(f in _JUNK_FLAGS for f in flags):
        return True
    if entry.get("key", "") in _JUNK_KEYS:
        return True
    # Reject purely numeric keys like '4', '6'
    key = entry.get("key", "")
    if key.isdigit():
        return True
    return False


def parse_help(
    help_text: str,
    positionals: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    params: list[dict[str, Any]] = []
    current_section = "General"
    seen: set[str] = set()

    for line in help_text.splitlines():
        # Section heading
        sec = SECTION_RE.match(line)
        if sec:
            current_section = sec.group(1).title()
            continue

        entries = parse_line(line, current_section)
        for entry in entries:
            key = entry["key"]
            if not key or key in seen:
                continue
            if _is_junk(entry):
                continue
            seen.add(key)
            params.append(entry)

    # Append positionals that weren't already covered by a flag param
    if positionals:
        for p in positionals:
            if p["key"] not in seen:
                params.append(p)

    return params

# ---------------------------------------------------------
# YAML builder
# ---------------------------------------------------------

def build_yaml(
    binary: str,
    name: str,
    category: str,
    params: list[dict[str, Any]],
) -> dict[str, Any]:

    flag_args_order: list[str] = []
    positional_args_order: list[str] = []
    yaml_params: dict[str, Any] = {}

    for p in params:
        is_positional = not p.get("flags")

        if is_positional:
            positional_args_order.append(p["key"])
        else:
            preferred = next(
                (f for f in p["flags"] if f.startswith("--")),
                p["flags"][0],
            )
            if p["type"] == "bool":
                flag_args_order.append(preferred)
            else:
                flag_args_order.extend([preferred, p["key"]])

        item: dict[str, Any] = {
            "label": p["key"].replace("_", " ").title(),
            "type": p["type"],
            "default": p["default"],
            "flags": p.get("flags", []),
            "section": p["section"],
            "description": p["description"],
        }

        if p.get("required"):
            item["required"] = True

        if "min" in p:
            item["min"] = p["min"]
        if "max" in p:
            item["max"] = p["max"]

        yaml_params[p["key"]] = item

    return {
        "name": name,
        "category": category,
        "binary": binary,
        "args_order": flag_args_order + positional_args_order,
        "params": yaml_params,
    }

# ---------------------------------------------------------
# Main
# ---------------------------------------------------------

def get_help(binary: str) -> str:
    help_variants = [["--help"], ["-h"], ["help"]]

    for variant in help_variants:
        try:
            result = subprocess.run(
                [binary, *variant],
                capture_output=True,
                text=True,
                timeout=10,
            )
            output = result.stdout or result.stderr
            if output:
                return output
        except Exception:
            pass

    raise RuntimeError(f"Unable to get help from {binary}")


_KNOWN_CATEGORIES = ["net", "wifi", "ble", "rf", "nfc", "ir", "gps", "system", "lora"]

_CATEGORY_DISPLAY = {
    "net": "Network",
    "wifi": "Wi-Fi",
    "ble": "Bluetooth",
    "rf": "RF",
    "nfc": "NFC",
    "ir": "IR",
    "gps": "GPS",
    "system": "System",
    "lora": "LoRa",
}

_STUB_TEMPLATE = '''\
from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class {class_name}(ShellTool):
    id = "{tool_id}"
    name = "{tool_name}"
    category = "{category_display}"
    icon = None
    tool_yaml = "{yaml_path}"
'''


def _prompt_category(binary: str) -> str:
    options = ", ".join(_KNOWN_CATEGORIES)
    print(f"Available categories: {options}")
    while True:
        raw = input(f"Category for '{binary}' [net]: ").strip().lower() or "net"
        if raw in _KNOWN_CATEGORIES:
            return raw
        print(f"  Unknown category '{raw}'. Choose from: {options}")


def _make_class_name(binary: str) -> str:
    parts = re.split(r"[-_]", binary)
    return "".join(p.capitalize() for p in parts) + "Tool"


def _make_tool_id(binary: str) -> str:
    return re.sub(r"[^a-z0-9_]", "_", binary.lower())[:32]


def main(binary: str) -> None:
    try:
        help_text = get_help(binary)
    except FileNotFoundError:
        print(f"Binary '{binary}' not found")
        sys.exit(1)
    except RuntimeError as e:
        print(str(e))
        sys.exit(1)

    positionals = parse_usage(help_text, binary)
    params = parse_help(help_text, positionals=positionals)

    if not params:
        print("No params detected")
        sys.exit(1)

    category = _prompt_category(binary)
    category_display = _CATEGORY_DISPLAY[category]

    data = build_yaml(
        binary=binary,
        name=binary.replace("-", " ").replace("_", " ").title(),
        category=category_display,
        params=params,
    )

    out_dir = Path(f"tools/{category}/shell_tools")
    out_dir.mkdir(parents=True, exist_ok=True)

    # Ensure __init__.py exists
    init_file = out_dir / "__init__.py"
    if not init_file.exists():
        init_file.write_text("")

    file_stem = binary.replace("-", "_")
    yaml_path = out_dir / f"{file_stem}.yaml"
    yaml_text = yaml.dump(
        data,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
    )
    yaml_path.write_text(yaml_text)
    print(f"Generated: {yaml_path}")

    # Generate ShellTool stub
    py_path = out_dir / f"{file_stem}.py"
    if py_path.exists():
        print(f"Skipped (exists): {py_path}")
    else:
        stub = _STUB_TEMPLATE.format(
            class_name=_make_class_name(binary),
            tool_id=_make_tool_id(binary),
            tool_name=binary.replace("-", " ").replace("_", " ").title(),
            category_display=category_display,
            yaml_path=f"tools/{category}/shell_tools/{file_stem}.yaml",
        )
        py_path.write_text(stub)
        print(f"Generated: {py_path}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python tools/scripts/gen_yaml.py <binary>")
        sys.exit(1)

    main(sys.argv[1])
