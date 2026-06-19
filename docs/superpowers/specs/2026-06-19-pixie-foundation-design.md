# pixie foundation — package + injected protocols

**Issue:** #179  
**Date:** 2026-06-19  
**Status:** approved

## Goal

Create the `pixie/` package skeleton with seam contracts that let the kit run with zero `flint.*` imports. No screens or widgets move yet (that is #180). This issue is purely the boundary.

## Package structure

```
pixie/
  __init__.py          # re-exports all protocols + key constants
  keys.py              # canonical key constant strings
  render_target.py     # RenderTarget protocol + MockRenderTarget
  capabilities.py      # Capabilities protocol + MockCapabilities
  theme_provider.py    # ThemeProvider protocol + MockThemeProvider
  status_provider.py   # StatusProvider protocol + MockStatusProvider
  process_runner.py    # ProcessRunner protocol + MockProcessRunner
```

Mocks live in the same file as their protocol. No `mocks/` subpackage at this stage.

## Protocol shapes

### `keys.py`

String constants matching bare strings used in every `on_key` handler today:

```python
UP = "UP"; DOWN = "DOWN"; LEFT = "LEFT"; RIGHT = "RIGHT"
OK = "OK"; BACK = "BACK"; TAB = "TAB"
KEY1 = "KEY1"; KEY2 = "KEY2"; KEY3 = "KEY3"; KEY4 = "KEY4"; KEY5 = "KEY5"
```

### `render_target.py`

`RenderTarget` — `Protocol` exposing the methods `ScaledDraw` actually provides:
- `text(xy, text, fill, font, **kw)`
- `rectangle(xy, fill, outline, width, **kw)`
- `line(xy, fill, width, **kw)`
- `ellipse(xy, fill, outline, width, **kw)`

`MockRenderTarget` holds a real `PIL.Image` (320×170 RGB) and a raw `PIL.ImageDraw.Draw` wrapping it. It implements each method by delegating to `ImageDraw`. Pillow is an allowed dependency for pixie. It does NOT use `ScaledDraw` (that lives in `flint.display.config` and would violate the boundary).

Ground truth: `flint/display/config.py` `ScaledDraw`.

### `capabilities.py`

`Capabilities` — `Protocol` with three read-only attributes:
- `has_keyboard: bool`
- `display_width: int`
- `display_height: int`

`MockCapabilities` defaults: `has_keyboard=True`, `display_width=320`, `display_height=170`.

Ground truth: `flint/hal/capabilities.py` `DeviceCapabilities`.

### `theme_provider.py`

`ThemeProvider` — `Protocol` exposing every token field from `flint/ui/theme.py` `Theme`:
- Colors: `bg`, `fg`, `accent`, `muted`, `status_bg` — `tuple[int, int, int]`
- Font sizes (px): `font_size_xs`, `font_size_sm`, `font_size_md`, `font_size_lg`, `font_size_icon`
- Layout: `status_bar_h`, `module_label_h`, `padding_x`, `padding_y`, `carousel_arrow_w`
- Optional: `font_icon_ttf: str | None`

`MockThemeProvider` returns the same default values as `Theme()` today (sourced from `flint/display/theme.py` tokens, hard-coded as literals so pixie has no flint import).

### `status_provider.py`

`StatusProvider` — `Protocol` with:
- `module_name: str`
- `battery: int | None`
- `time_str: str`
- `status_icons: list[str]`

Ground truth: what `StatusBar.render` consumes today (`flint/ui/status_bar.py`, fed by `AppShell` from `ctx`).

`MockStatusProvider` returns: `module_name="MOCK"`, `battery=100`, `time_str="00:00"`, `status_icons=[]`.

### `process_runner.py`

`ProcessRunner` — `Protocol` with:
```python
def run(
    self,
    argv: list[str],
    on_line: Callable[[str], None],
    is_killed: Callable[[], bool],
) -> int: ...
```

Matches `hal.sys_spawn` signature as used in `flint/shell/shell_tool.py:167`.

`MockProcessRunner` calls `on_line` with a single canned line `"mock output"` and returns `rc=0`. Does not actually spawn a subprocess (tests must remain sandbox-safe).

### `__init__.py`

Re-exports only — no logic:

```python
from pixie.keys import UP, DOWN, LEFT, RIGHT, OK, BACK, TAB, KEY1, KEY2, KEY3, KEY4, KEY5
from pixie.render_target import RenderTarget, MockRenderTarget
from pixie.capabilities import Capabilities, MockCapabilities
from pixie.theme_provider import ThemeProvider, MockThemeProvider
from pixie.status_provider import StatusProvider, MockStatusProvider
from pixie.process_runner import ProcessRunner, MockProcessRunner
```

## Import boundary enforcement

**Tool:** `import-linter` (added to `[project.optional-dependencies] dev`).

**Contract** in `pyproject.toml`:

```toml
[tool.importlinter]
root_packages = ["pixie", "flint", "tools"]

[[tool.importlinter.contracts]]
name = "pixie must not import flint"
type = "forbidden"
source_modules = ["pixie"]
forbidden_modules = ["flint"]
```

**`make lint`** gains `lint-imports` as a third step:

```makefile
lint:
    $(RUFF) check . && $(MYPY) flint/ tools/ && $(VENV)/bin/lint-imports
```

`mypy` scope stays `flint/ tools/` for now; `pixie/` is added in #180.

## Tests

Location: `tests/pixie/` — one file per protocol.

Each test file:
1. Constructs the mock.
2. Calls every method / reads every attribute.
3. Asserts no exception and correct return type.

**Import-contract test** (`tests/pixie/test_import_contract.py`):
- Writes a temp `.py` file containing `import flint` placed inside a fake `pixie/` namespace.
- Runs `lint-imports` as a subprocess.
- Asserts exit code is non-zero (contract violation detected).

## Constraints

- `pixie` may depend on **Pillow** only. No other third-party dependency. No `flint.*`.
- No screens, widgets, or tool code touched in this issue.
- `make lint` and `make test` must pass clean before the PR.
