---
name: port-to-flint
description: Use when porting a feature from ESP32Marauder, Bruce, or Raspyjack into flint-py. Drives the full workflow: understand → HAL → tool → verify, with strict TDD gates and architecture enforcement.
---

# Port-to-Flint

Strict, sequential, four-phase workflow. TDD gates block forward progress.
This skill is **rigid** — do not skip phases or gates.

## HARD CONSTRAINTS (always enforced, never negotiable)

- **NEVER read or write `docs/roadmap-features.md`** — too large, wastes tokens.
  If you are about to read it, stop and ask the developer to paste the relevant section.
- `init()` must return in < 16ms — all blocking I/O in worker threads
- No `shell=True`, no string interpolation in `sys_exec` calls — always `argv[]`
- Every new HAL method requires a mock before the tool is written
- All hardware access via `ctx.hal.*` — never directly
- **Assets go in `tools/<category>/assets/`** — never embed file content (HTML, templates,
  wordlists, payloads, configs) as Python string literals or in-code constants.
  Exception: single-line defaults that never need to be edited (e.g. a default timeout value).

---

## Phase 1 — Understand

You should have received context from the `/port` command. If not, ask:
1. "Paste the roadmap row for this feature."
2. "Which origins apply? [M] / [B] / [R]"
3. "What is the local path to each applicable origin repo?"

**Read origin source files** from the provided repo paths.
For each origin reference file listed in the roadmap row, read it directly.
Load the corresponding addendum from `origins/<origin>.md` in this skill directory.

**Determine tool type:**
- **ShellTool** — wraps an existing Linux binary; params map to CLI flags; use when the binary
  already exists and `ShellTool` + YAML covers the interaction
- **FlintTool** — custom render loop; use when output needs real-time rendering, complex state
  machine, or no suitable binary exists

**Determine HAL needs:**
- Read `flint/hal/base.py` and list existing methods
- If the feature requires hardware access not covered by existing methods → Phase 2 required
- If all needed HAL methods exist → skip to Phase 3

**Identify assets:**
- Does the feature ship with static files? (HTML portals, wordlists, config templates, IR codes,
  BLE UUIDs, etc.)
- If yes → these go in `tools/<category>/assets/` (see Phase 3 asset rules)

Summarize your findings to the developer before proceeding:
- Tool type (ShellTool / FlintTool) and why
- HAL methods needed (existing vs new)
- Assets to migrate and their target paths
- Target file path from roadmap

---

## Phase 2 — HAL (skip entirely if no new methods needed)

**Gate: do not start Phase 3 until `make test` is green for this phase.**

### 2a. Define the abstract method

Add to `flint/hal/base.py`:

```python
@abstractmethod
def <method_name>(self, <params>) -> <return_type>:
    """<one-line docstring describing what it returns>"""
    ...
```

Follow the style of existing methods in the file (no `@property`, no complex logic in base).

### 2b. Implement the mock

Add to `flint/hal/mock/<module>.py`. Mock must return **realistic fake data** — not empty
results. Study the existing mocks (`flint/hal/mock/wifi.py`, `flint/hal/mock/bt.py`) for
the pattern: hardcoded realistic dicts/lists that match the real schema.

### 2c. Implement the real

Add to `flint/hal/real/<module>.py`. Use `hal.sys_exec(argv)` for subprocess calls.
Never `shell=True`. Never build command strings — always `argv[]`.

### 2d. RED gate — write failing test first

**REQUIRED SUB-SKILL: invoke `superpowers:test-driven-development` now.**

Write a failing test in `tests/test_hal_<module>.py`:

```python
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import inspect
from flint.hal.factory import get_hal
from flint.hal.base import FlintHAL

def test_<method_name>_on_base():
    assert hasattr(FlintHAL, "<method_name>")
    assert getattr(inspect.getattr_static(FlintHAL, "<method_name>"), "__isabstractmethod__", False)

def test_mock_<method_name>_returns_expected_schema():
    hal = get_hal()
    result = hal.<method_name>(<test_args>)
    assert isinstance(result, <expected_type>)
    # if dict: assert all required keys present
    # if list: assert len > 0 and check first element schema
```

Run: `FLINT_MOCK_HAL=1 python -m pytest tests/test_hal_<module>.py -v`
Expected: FAIL (method not yet implemented).

### 2e. GREEN — implement until tests pass

Run: `FLINT_MOCK_HAL=1 python -m pytest tests/test_hal_<module>.py -v`
Expected: PASS.

Run: `make test` — must be fully green before Phase 3.

---

## Phase 3 — Tool

**Gate: do not start Phase 4 until `make lint && make test` are both green.**

### Asset rules (apply before writing any tool code)

If the feature requires static files, create `tools/<category>/assets/` and place files there.

| File type | Example | Never do |
|-----------|---------|----------|
| HTML portal templates | `tools/wifi/assets/portal_default.html` | inline HTML string in Python |
| Wordlists / dictionaries | `tools/wifi/assets/passwords.txt` | hardcoded list literal |
| IR code databases | `tools/ir/assets/tv_codes.csv` | embedded CSV string |
| BLE UUID/name lists | `tools/ble/assets/known_devices.json` | hardcoded dict |
| Config templates | `tools/system/assets/hostapd.conf.tpl` | multiline string constant |

Load assets at runtime using `importlib.resources` or a path relative to `__file__`:

```python
from pathlib import Path
_ASSETS = Path(__file__).parent / "assets"

# Usage inside the tool:
template = (_ASSETS / "portal_default.html").read_text()
```

Do not call `hal.storage_get/set` for bundled read-only assets — those HAL methods are for
user runtime data only.

### UI component reuse (check before writing render code)

Before writing any `render()` method, scan the existing widget library:

```
flint/shell/widgets/          ← Widget protocol + ready-made components
  widget.py                   ← Widget protocol (render takes rect)
  stat_card.py                ← single labeled metric card
  sparkline.py                ← scrolling mini line graph
  line_chart.py               ← full line chart
  stats_grid.py               ← 2×2 grid of StatCards
flint/shell/rich_output_screen.py  ← paginated layout with header / widgets / footer
```

**Decision rules:**

| Situation | Action |
|-----------|--------|
| The output is a dashboard of metrics | Use `RichOutputScreen` + `StatsGrid` / `StatCard` |
| The output is a time-series / signal graph | Use `Sparkline` or `LineChart` |
| A generic component covers the need | Use it — don't re-implement |
| No existing component fits, but the pattern is reusable (list, progress bar, table, etc.) | Create a new `Widget` in `flint/shell/widgets/` and write tests for it |
| The UI is truly tool-specific and unlikely to recur | Implement directly in `render()`, still following the design system |

When creating a new generic widget:
1. Place it in `flint/shell/widgets/<name>.py`
2. Implement the `Widget` protocol (`render(draw, img, rect)`)
3. Export it from `flint/shell/widgets/__init__.py`
4. Write a test in `tests/test_widget_<name>.py` that renders without raising

### Design system compliance

**Before writing any `render()` method, re-read `docs/design-system.md`.**

All visual output must comply with the FLINT design system:

- **Colors**: use only THEME tokens — `t.fg`, `t.bg`, `t.accent`, `t.border`, `SUCCESS`,
  `WARNING`, `ERROR`, `TEXT_MUTED`. Never hardcode RGB tuples.
- **Typography**: use `_default_font(size)` with sizes from the type scale (10/12/14/16/18/22px).
  Never pass a bare integer directly to PIL unless it came from a THEME token.
- **Screen structure**: every tool screen must follow the header / content / footer layout
  defined in the design system:
  ```
  ┌────────────────────────────┐
  │ TITLE                07:26 │  ← thin status bar, t.status_bar_h
  ├────────────────────────────┤
  │         CONTENT            │  ← plenty of negative space
  ├────────────────────────────┤
  │                    [OK]Run │  ← compact footer action, bottom-right
  └────────────────────────────┘
  ```
- **No decoration**: no gradients, no heavy shadows, no rounded corners beyond `radius-sm` (2px).
- **Spacing**: use multiples of 4px (4/8/12/16/20/24px). Reference `t.padding_x`, `t.padding_y`.
- **Glow**: cyan glow only for focus/selected/active state. Never overdo it.
- **Tone**: cold, silent, technical. Short labels. Avoid verbose status messages.

Checklist before committing any render changes:
- [ ] No hardcoded color tuples
- [ ] No inline font sizes outside THEME scale
- [ ] Status bar present (use existing shell rendering if available)
- [ ] Footer action label is short and bottom-right
- [ ] Negative space is preserved — content is not cramped

### If ShellTool

**3a. Generate YAML skeleton:**

```bash
python tools/scripts/gen_yaml.py <binary> > tools/<category>/<tool_id>.yaml
```

**3b. Edit the YAML** — review and fix:
- `name`: human-readable tool name
- `category`: must match an existing category in `flint/shell/categories.py` or add it
- `args_order`: the exact order params map to CLI args
- `params`: correct types (`string`, `int`, `iface`, `enum`), realistic defaults, min/max
- Add `description` fields for any non-obvious params

**3c. Create the tool file** `tools/<category>/<tool_id>.py`:

```python
from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool

@flint_tool
class <ToolClass>(ShellTool):
    id = "<tool_id>"
    icon = ""  # fa-<icon-name> — pick from docs/fa6-icons.md
    tool_yaml = "tools/<category>/<tool_id>.yaml"

    def display_parser(self, line: str) -> str | None:
        # Return None to suppress a line, return modified string to reformat
        # Keep raw if no filtering needed:
        return line
```

### If FlintTool

**3a. Create the tool file** `tools/<category>/<tool_id>.py`:

```python
import threading
from pathlib import Path
from PIL import Image
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font, DISPLAY_WIDTH
from flint.display.theme import THEME, SUCCESS, WARNING, ERROR, TEXT_MUTED

_ASSETS = Path(__file__).parent / "assets"  # only if tool has assets


@flint_tool
class <ToolClass>:
    id = "<tool_id>"
    name = "<Tool Name>"
    category = "<Category>"
    icon = ""  # fa-<icon-name>

    def __init__(self):
        self._running = False
        self._result = None
        self._error: str | None = None

    def init(self, ctx) -> None:
        # MUST return in < 16ms. Start thread for any I/O.
        self._ctx = ctx
        self._running = True
        self._error = None
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self) -> None:
        try:
            # All blocking HAL calls here
            self._result = self._ctx.hal.<method>(...)
        except Exception as e:
            self._error = str(e)
        finally:
            self._running = False

    def deinit(self, ctx) -> None:
        self._running = False  # worker checks this flag

    def render(self, draw: ScaledDraw, img: Image.Image) -> None:
        t = THEME
        y = t.status_bar_h + t.padding_y + 4
        font = _default_font(t.font_size_sm)

        if self._running:
            draw.text((t.padding_x, y), "WORKING...", fill=WARNING, font=font)
            return
        if self._error:
            draw.text((t.padding_x, y), f"ERROR: {self._error[:40]}", fill=ERROR, font=font)
            return
        # Draw result using THEME tokens. Never hardcode colors.
        # Use t.fg, t.accent, SUCCESS, WARNING, ERROR, TEXT_MUTED.

    def on_key(self, ctx, key: str) -> None:
        if key == "OK" and not self._running:
            self._running = True
            self._error = None
            threading.Thread(target=self._worker, daemon=True).start()
        # Handle UP/DOWN/LEFT/RIGHT/KEY1-5 as needed
```

### 3d. RED gate — write failing test first

**REQUIRED SUB-SKILL: invoke `superpowers:test-driven-development` now.**

Write failing tests in `tests/test_<tool_id>.py`:

```python
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.<category>.<tool_id> import <ToolClass>
    return <ToolClass>()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("<tool_id>")
    assert tool is not None
    assert tool.name
    assert tool.category


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed*1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)  # must not raise


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)  # let worker thread run if needed
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_on_key_ok_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)
```

Run: `FLINT_MOCK_HAL=1 python -m pytest tests/test_<tool_id>.py -v`
Expected: FAIL (ImportError or AttributeError — tool not yet written).

### 3e. GREEN — implement until tests pass

Run: `FLINT_MOCK_HAL=1 python -m pytest tests/test_<tool_id>.py -v`
Expected: PASS.

Run: `make lint && make test` — both must be green before Phase 4.

---

## Phase 4 — Verify

1. Run the emulator: `make run`
2. Navigate the menu to the new tool
3. Exercise the golden path (run it, see output)
4. Press BACK — confirm deinit behavior (no crash, tool exits cleanly)
5. Run `make test` one final time to confirm no regressions

**Roadmap update (developer does this manually):**
> "Port complete. Please update `docs/roadmap-features.md` manually:
> change the Status field for this feature from `🔲 Planned` to `✅ Implemented`
> (or `⚠️ Partial` if some aspects are missing).
> I will not read or write that file."

---

## Quick reference: existing HAL methods

```
wifi_scan() -> list[dict]            # keys: ssid, bssid, rssi, channel, security
wifi_connect(ssid, password)
wifi_disconnect()
wifi_monitor_mode(interface)         # raises FlintHWLimitationError if unsupported
wifi_disable_monitor_mode(interface)
bt_scan() -> list[dict]              # keys: name, addr, rssi
bt_advertise(name)
bt_stop_advertise()
ir_send(pattern: bytes, freq_hz)
ir_receive(timeout) -> bytes
storage_get(ctx, tool_id, key) -> str | None
storage_set(ctx, tool_id, key, value)
storage_delete(ctx, tool_id, key)
sys_exec(argv: list[str]) -> tuple[int, str]   # NEVER shell=True
sys_memory_mb() -> int
sys_cpu_percent() -> float
sys_net_interfaces() -> list[str]
```

## Quick reference: THEME tokens

```python
from flint.display.theme import THEME, SUCCESS, WARNING, ERROR, TEXT_MUTED, TEXT_PRIMARY
t = THEME
# Colors: t.fg, t.bg, t.accent, t.border
# Sizes:  t.font_size_sm, t.font_size_xs, t.padding_x, t.padding_y, t.status_bar_h
# Fonts:  _default_font(size) from flint.display.config
# Never hardcode RGB tuples in tool render() methods.
```