# Tool Development: Guidelines & Best Practices

All security research tools in `flint` live in this directory and must adhere to the tool contract defined in `flint/core/tool.py`.
These tools are intended for authorized security testing, penetration testing on networks you own or have explicit written permission to test, and educational research.

## Add a new tool (5 steps)

1. Create `tools/<category>/<tool_id>.py`
2. Define a class decorated with `@flint_tool` with `id`, `name`, `category`
3. Implement `init`, `deinit`, `render`, `on_key`
4. Run `make test` — registry validates the contract automatically
5. Open a PR

Place tools in the relevant subdirectory (`tools/wifi/`, `tools/net/`, `tools/system/`, etc.). Create a new directory if a new category is justified. Naming convention: `tools/<category>/<tool_id>.py`.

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
    tool_yaml = "tools/net/ping.yaml"   # YAML defines params, binary, args_order

    def display_parser(self, line: str) -> str | None:
        return line  # optional: filter or reformat output lines
```

Generate a YAML skeleton from `--help`:
```bash
python tools/scripts/gen_yaml.py <binary>
```
Then manually review the generated YAML (especially `args_order` and types).

**Never copy-paste `_start_run`.** Override `_build_argv` to customise the command line. Copy-pasting `_start_run` silently bypasses `process_runner` injection and breaks integration tests. `OutputScreen` and `RichOutputScreen` own their own footers — do not add a second `render_key_hints` call in tool `render()`. (ADR-0011)

## Key assignment order (ADR-0012)

Assign actions to keys in strict priority order — no skipping:

| Priority | Key | Typical use |
|----------|-----|-------------|
| 1 | `OK` | Primary action (start, confirm, run) |
| 2 | `BACK` | Exit / cancel (always reserved) |
| 3 | `TAB` | Secondary action (toggle, alternate view) |
| 4 | `F1` / `KEY1` | **Help (reserved)** — intercepted by `ToolScreen`; do not use for other actions |
| 5 | `F2` / `KEY2` | Additional action |
| 6 | `F3` / `KEY3` | Additional action |
| 7 | `F4` / `KEY4` | Additional action |

`OK` must always be the entry point to the primary action. A tool may not use `TAB` for an action while `OK` is idle.

Physically: `OK` = Enter, `BACK` = the **ESC** key (long-press already surfaces as `LONG_BACK`, handled by the shell as "return to home"), `TAB` = the **TAB** key. `KEY1`–`KEY4` are not yet confirmed against physical scancodes — see the root [CLAUDE.md](../CLAUDE.md#physical-keyboard-reference) and the official [CardputerZero key specification](https://cardputer.cc/#/documents/cp0-keys).

## Help text (mandatory, ADR-0014)

Every tool must define `help_text` as a class attribute immediately after `icon`:

```python
    help_text = """\
# Tool Name
One-line description of what the tool does.

# Controls
OK      Primary action
TAB     Secondary action (if any)
BACK    Exit
"""
```

- Lines starting with `#` are rendered as headings (accent color).
- All other lines are body text (muted color). Scroll is automatic.
- F1 is **reserved for help**. Never use F1 / KEY1 for any other action.
- For rich help (custom layout), define `help_painter` instead or alongside `help_text`.
- Display labels in `help_text` must use human-readable tokens (`F1`–`F4`, `TAB`) — never `KEY1`–`KEY5`.

## UI rules (enforced at PR review)

See [flint/ui/CLAUDE.md](../flint/ui/CLAUDE.md) for the full widget and screen reference.

Non-negotiable rules for tool code:

- **Key hints:** Always use `render_key_hints(draw, img, hints)` from `flint.ui.key_hints`. Never write `"[OK] ..."` strings directly in `render()`.
- **Widgets:** Use `Button`, `TextInput`, `SelectField`, `Modal` from `flint.ui.widgets`. Do not reimplement these inline.
- **Focus:** Use `FocusRing` from `flint.ui.focus` for any screen with more than one interactive element.
- **Drawing primitives:** Import `draw_button`, `draw_badge`, `draw_card`, `draw_alert` from `flint.ui.primitives`. Never from `flint.display.theme`.
- **Color tokens:** Import colors and `TEXT_SIZE` from `flint.display.theme` only. No hardcoded hex values.
- **Device capabilities:** Check `ctx.capabilities.has_keyboard` before assuming keyboard input.
- **Layer graph:** Tools import from `flint.ui.*`, `flint.display.*`, `flint.hal.*`, `flint.core.*`. The only permitted import from `flint.shell.*` is `ShellTool`.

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

**Reference implementation:** the RF tools (`tools/rf/rf_listen.py`, `rf_scan.py`,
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
