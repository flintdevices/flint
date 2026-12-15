# Tool Development: Guidelines & Best Practices

All security research tools in `flint` live in this directory and must adhere to the tool contract defined in `flint/core/tool.py`.
These tools are intended for authorized security testing, penetration testing on networks you own or have explicit written permission to test, and educational research.

## Add a new tool (5 steps)

1. Create `tools/<category>/<tool_id>.py`
2. Define a class decorated with `@flint_tool` with `id`, `name`, `category`
3. Implement `init`, `deinit`, `render`, `on_key`
4. Run `make test` — registry validates the contract automatically
5. Open a PR

User-visible text must be translatable: `tr("…")` for labels, `N_("…")` for
`name`, `category` and `help_text`. Run `/i18n-sync` before opening the PR (see
[docs/i18n.md](../docs/i18n.md)).

Place tools in the relevant subdirectory (`tools/wifi/`, `tools/net/`, `tools/rf/`, `tools/nfc/`, `tools/system/`, etc.). ShellTools go in `<category>/shell_tools/` next to their YAML. Create a new directory if a new category is justified. Naming convention: `tools/<category>/<tool_id>.py`.

## Mandatory contract

- **Decorator:** Every tool class MUST be decorated with `@flint_tool`.
- **`init()`:** Must return in less than 16 ms. Any blocking or long-running operation MUST run in a separate thread.
- **`deinit()`:** Must be idempotent — safe to call multiple times, including when `init()` failed partially.
- **`render()`:** Called every frame. Keep drawing operations efficient; no blocking calls.
- **`on_key()`:** Returns `"BACK"` (as a string) to signal that the tool wants to exit. Return `None` or nothing otherwise.

## Privileged binaries

If your tool wraps a binary that needs `cap_net_raw` or `cap_net_admin` (raw sockets,
monitor mode, packet injection, ARP probes, etc.) and that binary is not already in the
capability map, you must:

1. Add a `setcap` call for the binary to the `ExecStart` of `flint-caps.service` in
   `packaging/postinst` (two places: the immediate block and the service unit).
2. Add a row to the capability map table in `docs/privilege-model.md`.

Do not use `sudo`, `shell=True`, or direct `subprocess` with privilege escalation. The HAL
contract requires `hal_sys_exec(argv[])` — the binary must carry its own capability bit.

## ShellTool — wrapping CLI utilities

For tools that wrap a Linux binary (nmap, ping, curl, etc.), inherit from `ShellTool` instead of implementing the full protocol manually.

```python
from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool

@flint_tool
class PingTool(ShellTool):
    id = "ping"
    tool_yaml = "tools/net/shell_tools/ping.yaml"   # YAML defines params, binary, args_order

    def display_parser(self, line: str) -> str | None:
        return line  # optional: filter or reformat output lines
```

Generate a YAML skeleton from `--help`:
```bash
python tools/scripts/gen_yaml.py <binary>
```
Then manually review the generated YAML (especially `args_order` and types).

**Never copy-paste `_start_run`.** Override `_build_argv` to customise the command line. Copy-pasting `_start_run` silently bypasses `process_runner` injection and breaks integration tests. `OutputScreen` and `RichOutputScreen` own their own footers — do not add a second `render_key_hints` call in tool `render()`. (ADR-0011)

## Key assignment (ADR-0022)

| Key (physical) | Token | Use |
|---|---|---|
| Enter / ok | `OK` | Primary action (start, confirm, run). Every screen must work with `OK` + `ESC` + arrows alone. |
| ESC | `BACK` | Exit / cancel — always. Held = return HOME (`LONG_BACK`). |
| TAB | `TAB` | Move focus to the next field only (forms, multi-field screens; gameplay key in games). **Every** other action — including Mode, Sort and view toggles — goes to a slot. |
| 4 5 6 7 8 | `KEY1`…`KEY5` | Secondary actions, left to right by importance. No gaps, at most 5. |
| h | `HELP` | Reserved — `ToolScreen` opens your `help_text`. Never handle it in a tool. |

The number keys and `h` are remapped by the input filter only while no text field is being edited, so they never steal typed characters. **A tool that hosts a `StringEditor`/`TextInput` must implement `is_text_editing(self, ctx)`** returning `True` while the field has focus (enforced by `tests/test_text_editing_contract.py`).

fn+F-keys are **not** action keys (they need two hands). Never bind `"F2"` etc.; bind the slot constants from `pixie.keys` (`KEY1`…`KEY5`) — `key-hint-guard` rejects `"KEYn"` string literals.

### Footer: one of two modes per screen, never both

**Positional action bar** — when the screen binds any slot. One label per slot, drawn over its physical key; `OK`/`ESC` are implicit:

```python
from flint.ui.key_hints import render_action_bar
render_action_bar(draw, img, ["Save", "Delete"])   # keys 4 and 5
```

- Labels must fit **48 px** — **6 characters** in the device font (JetBrains Mono 12 px, monospace). `tests/test_action_bar_labels.py` measures every label literal in `render_action_bar(...)`, `actions=` and `*slot*`/`*_actions` methods with the real TTF. Overflow is clipped with "…" as a safety net, not as a design.
- When the primary action would otherwise be invisible (e.g. Start/Stop on a capture screen), mirror it on slot 1 and accept both `OK` and `KEY1`.
- A slot action that deletes saved data (files, remotes, tags) must ask for confirmation (`Modal`) — a single bare key fires it.
- Keep the slot list and the key dispatch in **one** place (e.g. a `_slot_actions()` method returning `(label, action)` pairs) so the label on screen and the key that fires it can never drift apart.

**Text hint footer** — when the screen only uses `OK`, `ESC`, `TAB` or letters. Up to 4 hints, physical key names:

```python
render_key_hints(draw, img, [("OK", "Open"), ("▲▼", "Move"), ("ESC", "Back")])
```

## Help text (mandatory, ADR-0014 contract, ADR-0022 key)

Every tool must define `help_text` as a class attribute immediately after `icon`:

```python
    help_text = """\
# Tool Name
One-line description of what the tool does.

# Controls
OK      Primary action
4       Secondary action (if any)
5       Another action (if any)
ESC     Exit
"""
```

- Lines starting with `#` are rendered as headings (accent color).
- All other lines are body text (muted color). Scroll is automatic.
- Help opens with **`h`** (fn+1 / `F1` stays as an alias). The status bar shows `h:help` — no footer slot is used.
- For rich help (custom layout), define `help_painter` instead or alongside `help_text`.
- Name keys in `help_text` as printed on the keyboard (`4`, `TAB`, `ESC`) — never `KEY1`–`KEY5` or `F2`.

## UI rules (enforced at PR review)

See [flint/ui/CLAUDE.md](../flint/ui/CLAUDE.md) for the full widget and screen reference.

Non-negotiable rules for tool code:

- **Footer:** Always use `render_action_bar` or `render_key_hints` from `flint.ui.key_hints` (see Key assignment above). Never write `"[OK] ..."` strings directly in `render()`.
- **Widgets:** Use `Button`, `TextInput`, `SelectField`, `Modal` etc. from `pixie.widgets` (flint.ui has no widgets module). Do not reimplement these inline.
- **Focus:** Use `FocusRing` from `flint.ui.focus` for any screen with more than one interactive element.
- **Drawing primitives:** Import `draw_button`, `draw_badge`, `draw_card`, `draw_alert` from `flint.ui.primitives`. Never from `flint.display.theme`.
- **Color tokens:** Import colors and `TEXT_SIZE` from `flint.display.theme` only. No hardcoded hex values.
- **Device capabilities:** Check `ctx.capabilities.has_keyboard` before assuming keyboard input.
- **Layer graph:** Tools import from `pixie.*`, `flint.ui.*`, `flint.display.*`, `flint.hal.*`, `flint.core.*`. The only permitted import from `flint.shell.*` is `ShellTool`.

## Rich visuals for beginners (product requirement)

A tool screen must be usable by someone who has never done RF/Wi-Fi/NFC work. Raw text lines
and `draw_badge` chips alone are **not enough**: show what is happening, where the user is in
the flow, and what to do next — visually.

Every tool screen should answer three questions at a glance, without reading prose:

1. **Where am I?** A step indicator for multi-step flows (`StepTracker`: Tune → Listen → Replay).
2. **What is the device doing right now?** Live motion/feedback — `RadarPulse` while listening or
   sweeping, `ProgressBar` for anything with a timeout or a known total. Never a frozen
   "Scanning..." string.
3. **What did I get / what do I do next?** Show the data as a picture (`PulseTrain` for a captured
   signal, `SpectrumBars` for a band sweep, `SignalMeter` for strength, `FreqDial` for tuning), then a
   plain-language sentence ("Signal captured — press OK to send it again"), then the key hints.

Rules:

- Prefer a pixie widget over a number: signal strength is a `SignalMeter` with a WEAK/FAIR/STRONG
  word, not "-72 dBm" alone. Keep the number as secondary detail.
- Errors and empty states are guidance, not dead ends: say what was tried and what to try next
  (`draw_alert`), e.g. "Nothing heard. Hold the remote close and press it again."
- Name jargon once in plain words (e.g. "433.92 MHz · most remotes and garage doors").
- If a visual is missing, add a reusable widget to `pixie/widgets/` (zero `flint.*` imports) rather
  than hand-drawing inside the tool — see the `pixie-widget-authoring` skill.
- Animated visuals take their phase from the clock (`time.monotonic()`), never from `sleep` in
  `render()`.

**Reference implementation:** the RF tools (`tools/rf/subghz.py`, `rf_scan.py`,
`rf_spectrum.py`).

**Review backlog:** the other categories (Wi-Fi, Bluetooth, NFC, IR, LoRa, System, …) have not been
audited against this requirement yet. Review them one category at a time, ideally via the
`ui-review` skill, and open a GitHub issue per category.

## Verification

```bash
make test   # registry validates tool contract
make lint   # ruff + mypy
```

Both must pass clean before any PR.
