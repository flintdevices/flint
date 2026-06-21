# Fix Lint Backlog — shell-override, key-hint, raw-color guards

## Context

**Project:** flint — offensive security firmware for CardputerZero, written in Python.
**Working directory:** repo root.
**Verification:** `make lint && make test` must pass clean at the end.

Four static analysis guards were recently added to `make lint`. Three have allowlists
containing files that were already violating the rules when the guards were introduced.
This task is to fix all allowlisted files and empty the allowlists.

---

## Guard 1 — shell-override-guard (5 files)

**Rule (ADR-0011):** `ShellTool` subclasses must override `_build_argv`, not `_start_run`.
Overriding `_start_run` bypasses `process_runner` injection and breaks integration tests.

**Why these 5 files override `_start_run`:** They need to do more than just change the argv.
They wire up a parser, create rich output screens, and pass an `on_line` callback to
`_run_argv(argv, screens=screens, on_line=on_line)`. The base class `_start_run` only calls
`self._run_argv(self._build_argv())` with no support for `screens` or `on_line`.

**Correct fix:** Add a `_make_run_config()` hook to the base class in
`flint/shell/shell_tool.py`. The base `_start_run` calls this hook instead of `_build_argv`
directly. Subclasses override `_make_run_config()` instead of `_start_run`.

```python
# In ShellTool base class — flint/shell/shell_tool.py
from typing import Callable

def _make_run_config(
    self,
) -> tuple[list[str], list | None, Callable[[str], None] | None]:
    """Return (argv, screens, on_line) for _start_run.

    Override instead of _start_run when the tool needs a parser or rich screens.
    Return screens=None to fall back to _build_output_screens().
    Return on_line=None to use the default push_line behaviour.
    """
    return self._build_argv(), None, None

def _start_run(self) -> None:
    assert self._param_screen is not None
    assert self._ctx is not None
    argv, screens, on_line = self._make_run_config()
    self._run_argv(argv, screens=screens, on_line=on_line)
```

Then migrate each of the 5 violating files from `_start_run` to `_make_run_config`:

```
tools/net/shell_tools/ping.py
tools/net/shell_tools/mtr.py
tools/net/shell_tools/nmap.py
tools/net/shell_tools/arp_scan.py
tools/wifi/shell_tools/airodump_ng.py
```

Pattern for each migration (example — ping.py):

```python
# Before
def _start_run(self) -> None:
    argv = self._param_screen.build_argv()
    stats = PingStats(host=argv[-1])
    parser = PingParser(host=argv[-1])
    screens = self._make_screens(stats)
    def on_line(line): parser.feed(line); self._update_cards()
    self._run_argv(argv, screens=screens, on_line=on_line)

# After
def _make_run_config(self):
    argv = self._param_screen.build_argv()
    stats = PingStats(host=argv[-1])
    parser = PingParser(host=argv[-1])
    screens = self._make_screens(stats)
    def on_line(line): parser.feed(line); self._update_cards()
    return argv, screens, on_line
```

After migrating all 5 files, **empty** `tools/shell_override_allowlist.txt` (keep the
comment header, remove all file paths).

---

## Guard 2 — key-hint-guard (23 files)

**Rule (ADR-0012):** Hint bar display labels must use `TAB` / `F1`–`F4`, never `KEY1`–`KEY5`.
`KEY1`–`KEY5` are backend-only key tokens. Hardware-agnostic display labels are mandatory.

**Mechanical fix:** In each file below, find every string literal containing `KEY1`–`KEY5`
that is used as a display label (first element of a hint tuple, or standalone label string)
and replace it with the corresponding `F` token:

| Replace | With |
|---------|------|
| `"KEY1"` | `"F1"` |
| `"KEY2"` | `"F2"` |
| `"KEY3"` | `"F3"` |
| `"KEY4"` | `"F4"` |
| `"KEY5"` | `"TAB"` (or `"F4"` if F4 is already taken) |

Also update `on_key` handlers: they must accept **both** tokens for the same action,
e.g. `key in ("KEY1", "F1")` — do NOT remove the `KEY1` branch from `on_key`, only
from display labels. The key handler must keep `KEY1` for hardware compatibility.

Files to fix:

```
tools/ble/ble_spam.py
tools/ble/findmy_beacon.py
tools/companion/codegotchi.py
tools/games/pong.py
tools/games/tetris.py
tools/gps/gps_info.py
tools/ir/tvbgone.py
tools/lora/lora_radio.py
tools/net/anomaly_detector.py
tools/net/cctv_scanner.py
tools/nfc/nfc_scan.py
tools/rf/nrf24_mousejack.py
tools/rf/rf_scan.py
tools/system/file_manager.py
tools/system/web_server_tool.py
tools/wifi/eapol_inject.py
tools/wifi/evil_twin.py
tools/wifi/karma.py
tools/wifi/multissid_tracker.py
tools/wifi/probe_scan.py
tools/wifi/station_scan.py
tools/wifi/wpa_crack.py
tools/wifi/wps_attack.py
```

After fixing all 23 files, **empty** `tools/key_hint_allowlist.txt` (keep the comment header).

---

## Guard 3 — raw-color-guard (5 files)

**Rule (ui-review TH2–TH9):** Tool files must not import or reference raw color constants.
Use theme tokens via `_t = theme or Theme()` instead.

| Deprecated constant | Theme token | Notes |
|---|---|---|
| `TEXT_MUTED` | `_t.muted` | |
| `TEXT_PRIMARY` | `_t.fg` | |
| `TEXT_SECONDARY` | `_t.muted` | |
| `TEXT_ACCENT` | `_t.accent` | |
| `TEXT_SIZE["xs"]` etc. | `_default_font(_t.font_size_xs)` etc. | `TEXT_SIZE` dict removed |
| `BG_SECONDARY` | `_t.status_bg` | |
| `BG_PRIMARY` | `_t.bg` | |
| `CYAN_500` / `CYAN_400` | `_t.accent` | |
| `STONE_700` | `_t.muted` | used as separator color |
| `VOID` | `_t.bg` | |

Exceptions (still valid — do NOT replace): `SUCCESS`, `WARNING`, `ERROR`, `INFO`, `BG_ELEVATED`.

**Pattern:** Every render method that uses these constants must:
1. Accept `theme=None` parameter if it doesn't already.
2. Resolve `_t = theme or Theme()` at the top of the method.
3. Replace all deprecated constant references with `_t.*` equivalents.
4. Remove the deprecated names from imports (keep `SUCCESS`/`WARNING`/`ERROR`/`INFO`).

Imports needed:
```python
from flint.ui.theme import Theme
from flint.display.config import _default_font  # for font sizes
```

Font size mapping:
```python
# Before
font = _default_font(TEXT_SIZE["xs"])
font = _default_font(TEXT_SIZE["sm"])
font = _default_font(TEXT_SIZE["base"])
font = _default_font(TEXT_SIZE["2xl"])

# After
font = _default_font(_t.font_size_xs)
font = _default_font(_t.font_size_sm)
font = _default_font(_t.font_size_md)
font = _default_font(_t.font_size_xl)   # check pixie/tokens.py for exact mapping
```

Files to fix:

```
tools/games/tetris.py
tools/net/shell_tools/arp_scan.py
tools/net/shell_tools/nmap.py
tools/net/shell_tools/ping.py
tools/wifi/evil_portal.py
```

After fixing all 5 files, **empty** `tools/raw_color_allowlist.txt` (keep the comment header).

---

## Reference files

Before touching any file, read these to understand the current API:

- `flint/shell/shell_tool.py` — ShellTool base, `_run_argv` signature, `_start_run`
- `flint/ui/theme.py` — Theme dataclass, all `_t.*` attributes
- `pixie/tokens.py` — color token values and font size constants
- `docs/design-system.md` — visual rules

---

## Order of execution

1. Modify `flint/shell/shell_tool.py` — add `_make_run_config()` hook.
2. Migrate the 5 shell-override files.
3. Fix the 23 key-hint files.
4. Fix the 5 raw-color files.
5. Empty all three allowlists (keep comment headers).
6. Run `make lint && make test` — both must pass clean.
7. If `make test` fails on a migrated file, the `_make_run_config` signature or return
   value is wrong — check how `process_runner` is injected in the relevant test file.

---

## Verification

```bash
make lint   # must show all guards OK with 0 allowlisted
make test   # must show 0 failures
```

The guards fail fast and print exact file:line for any remaining violation.
