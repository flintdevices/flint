---
name: shell-tool-implementation
description: Use when adding a new shell tool to flint that wraps a Linux CLI binary (nmap, ping, curl, dig, etc.), or when reviewing/improving an existing shell tool YAML and Python stub.
---

# Shell Tool Implementation

## Overview

Wrapping a Linux CLI binary in flint requires two artifacts: a refined YAML (params + args_order) and a Python class that inherits `ShellTool`. The generator produces a raw YAML; manual refinement is **always required** before the tool is usable.

## Mode detection

Before starting, check whether files already exist:

```
tools/<category>/shell_tools/<binary>.yaml  ← exists?
tools/<category>/shell_tools/<binary>.py    ← exists?
```

- **Neither exists** → CREATE: run gen_yaml.py, then refine (Steps 1–4 below)
- **Files exist** → REVIEW: audit existing files against the quality checklist (see "Review mode" section)

## Workflow (CREATE)

```
1. Generate raw YAML with gen_yaml.py
2. Refine the YAML (prune, fix types, set defaults, fix args_order)
3. Review/adjust the Python stub
4. make test && make lint
```

---

## Step 1 — Generate

```bash
python tools/scripts/gen_yaml.py <binary>
# interactive prompt: choose category (net, wifi, ble, rf, nfc, ir, gps, system, lora)
# outputs: tools/<category>/shell_tools/<binary>.yaml
#          tools/<category>/shell_tools/<binary>.py
```

---

## Step 2 — Refine the YAML

The generator always over-generates. Apply every rule below before moving on.

### 2a. Prune params

Remove params that are:
- Too advanced / rarely used (curl has 100+ flags; keep ~10 that matter)
- Already handled by the Python class logic (e.g. nmap's scan type is an `enum`, not raw flags)
- Meaningless on the target device (e.g. `--manual`, `--version`, GUI flags)

**Target: 3–12 params per tool. Fewer is better.**

### 2b. Fix types

| Situation | Correct type |
|-----------|-------------|
| IP / hostname | `string` (not `host`) |
| Port number | `int` with `min: 1`, `max: 65535` |
| Count / retry / TTL | `int` with sensible `min`/`max` |
| Timeout in seconds | `int` with `min: 1`, `max: 60` |
| File path | `file` |
| Toggle flag | `bool` |
| Fixed set of choices | `enum` with `choices:` list |
| URL | `string` (not `url`) |

The generator assigns `host`, `duration`, `url` types — these are rarely right. Convert them.

### 2c. Set real defaults

Every param needs a practical default, not `0` or `''`:

```yaml
host:
  default: "8.8.8.8"   # not ""
count:
  default: 4            # not 0
timeout:
  default: 2            # not 0
```

### 2d. Fix args_order

`args_order` drives how the binary is called. The generator gets this wrong for complex tools.

**Format:**
```yaml
args_order: ["-c", "count", "-W", "timeout", "host"]
```

Rules:
- Boolean flags: just the flag string, e.g. `"-n"`
- Value flags: flag string then param key, e.g. `["-p", "port"]`
- Positional args: just the key, at the end, e.g. `"host"`
- **Omit params that should never appear** (handle them in `_build_argv` instead)

When the tool needs complex argv logic (nmap scan types, conditional flags), set `args_order: []` and override `_start_run` / `_build_nmap_argv` in the Python class.

### 2e. Add required: true for mandatory params

```yaml
host:
  required: true
```

### 2f. Minimal YAML reference (ping as gold standard)

```yaml
name: Ping
category: Network
binary: ping
args_order: ["-c", "count", "-W", "timeout", "host"]

params:
  host:
    label: "Host"
    type: string
    default: "8.8.8.8"
    required: true

  count:
    label: "Count"
    type: int
    default: 4
    min: 1
    max: 99

  timeout:
    label: "Timeout"
    type: int
    default: 2
    min: 1
    max: 30
```

Note: `flags:`, `section:`, `description:` are optional. The UI works without them. Add `description:` only when the label is ambiguous.

---

## Step 3 — Review the Python stub

The generator creates a minimal stub. For simple output-only tools, it works as-is:

```python
@flint_tool
class WhoisTool(ShellTool):
    id = "whois"
    name = "Whois"
    category = "Network"
    icon = None
    tool_yaml = "tools/net/shell_tools/whois.yaml"
```

Enhancements to add when needed:

| Need | What to add |
|------|-------------|
| Filter/reformat output | `display_parser(self, line) -> str \| None` |
| Custom argv logic | `_start_run(self)` override (see nmap.py) |
| Rich output (stats, charts) | `_build_output_screens(self, ...)` + `RichOutputScreen` |
| Live-updating widgets | `_update_cards(self)` called from the worker thread |

Import paths:
```python
from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool
from flint.ui.screens.output_screen import OutputScreen
from flint.ui.screens.rich_output_screen import RichOutputScreen, WidgetLayout
from flint.display.theme import TEXT_PRIMARY, SUCCESS, ERROR, WARNING
```

---

## Step 4 — Verify

```bash
make test    # registry validates tool contract
make lint    # ruff + mypy
```

---

---

## Review mode (existing tool)

When the YAML and/or Python stub already exist, audit against this checklist and apply fixes directly:

**YAML:**
- [ ] Param count ≤ 12 — prune low-value flags
- [ ] No `type: host`, `type: url`, `type: duration` left over from generator
- [ ] All params have sensible non-empty `default` (no bare `''` or `0` for required fields)
- [ ] Required params have `required: true`
- [ ] `args_order` matches actual param keys (no orphan entries, no missing entries)
- [ ] No flag strings with spaces in args_order (e.g. `"-d  --debug"` → `"-d"`)
- [ ] `min`/`max` set on `int` params where appropriate

**Python:**
- [ ] Class decorated with `@flint_tool`, inherits `ShellTool`
- [ ] `tool_yaml` path is correct
- [ ] If argv is complex, `_start_run`/`_build_argv` override is present
- [ ] No raw `subprocess` calls outside the established threading pattern
- [ ] `display_parser` present if output lines benefit from filtering

Apply all fixes, then run `make test && make lint`.

---

## Common Mistakes

| Mistake | Fix |
|---------|-----|
| Keeping all 80+ curl flags | Prune to ≤12 that are actually useful |
| `type: host` or `type: url` from generator | Change to `type: string` |
| `default: ''` for a required host field | Set a sensible example: `default: "example.com"` |
| `args_order` includes flags for pruned params | Remove them from args_order too |
| Spaces in flag strings in args_order: `"-d  --debug"` | Split: `"-d"` only, or use the long flag |
| `_start_run` missing for complex argv | Override it; don't fight args_order |
| `icon = None` left when a relevant icon exists | Set `icon = chr(0xF...)` from the icon map |

## Translations

User-visible text is translated with gettext (`docs/i18n.md`, ADR-0042).
Write it translatable from the first draft: `tr("…")` for labels and titles,
`N_("…")` for `name`/`category`/`help_text` class attributes (inside `pixie/`
import from `pixie.i18n`), placeholders in the msgid, no concatenation of
translated pieces. Before the PR run `/i18n-sync` so the catalogs and
`flint/lint/i18n_migrated.txt` are updated.

YAML `label` and `description` fields are not extracted automatically yet.
Keep them in English and mention this limitation in the PR.
