# Bootstrap Screen Design

**Date:** 2026-05-29
**Status:** Approved

## Overview

A splash/bootstrap screen shown at application startup before the main `Shell` is created. It displays branding, validates tool dependencies, and blocks or warns the user accordingly.

## Goals

- Show project name, version, and pixelated mascot for a configurable duration
- Collect declared dependencies from all registered tools
- Block launch (with override option) if required dependencies are missing
- Warn (non-blocking) if optional dependencies are missing
- Abort cleanly if the user presses BACK on any error/warn state

## Architecture

### New files

| File | Responsibility |
|------|---------------|
| `flint/assets/images/flint_mascot_pixeled.png` | Mascot image copied from `docs/` |
| `flint/ui/screens/bootstrap_screen.py` | Bootstrap screen class |
| `flint/core/dependency.py` | `Dependency` dataclass + `collect_deps()` |

### Modified files

| File | Change |
|------|--------|
| `flint/main.py` | Adds `_run_bootstrap()` mini-loop before `Shell` creation |
| `flint/core/tool.py` | Documents optional `dependencies` attribute convention |
| `flint/config.py` | Adds `VERSION` constant |

### Untouched

`Shell`, `NavStack`, `Registry.discover()` — bootstrap runs entirely before these are instantiated.

## `Dependency` dataclass (`flint/core/dependency.py`)

```python
@dataclass
class Dependency:
    name: str          # binary or module name (e.g. "nmap")
    required: bool     # True = required, False = optional
    check: str | None  # custom check command; None = shutil.which(name)
```

`collect_deps(registry) -> tuple[list[Dependency], list[Dependency]]`

- Iterates all registered tools via `registry.all()`
- Reads `getattr(tool, "dependencies", [])`
- Verifies each dep: `shutil.which(name)` by default; if `check` is set, runs it via `subprocess` and checks return code
- Returns `(missing_required, missing_optional)`

### Tool usage example

```python
from flint.core.dependency import Dependency

@flint_tool
class NmapTool:
    dependencies = [Dependency("nmap", required=True)]
```

## `BootstrapScreen` (`flint/ui/screens/bootstrap_screen.py`)

### Configuration

```python
BOOTSTRAP_DURATION: float = 3.0  # seconds; module-level constant
```

### States

| State | Trigger | Description |
|-------|---------|-------------|
| `SPLASH` | Initial | Branding display with auto-advance timer |
| `ERROR` | Required deps missing | Scrollable list, red header, override option |
| `WARN` | Optional deps missing | Scrollable list, yellow header, continue option |

**Transition logic:**
`SPLASH` → (after duration) → `ERROR` if required missing → `WARN` if optional missing → `done = True`

If no deps are missing: `SPLASH` → `done = True` immediately after duration.

### Layout — SPLASH state (320×170px)

Centered vertically:
1. Project name "FLINT" — large font, accent color
2. Mascot image — ~64×64px, centered horizontally
3. Version string (e.g. `v0.1.0`) — xs font, muted color

### Layout — ERROR / WARN states

- Header line: "MISSING REQUIRED DEPS" (red) or "OPTIONAL DEPS MISSING" (yellow)
- Scrollable list of dep names (reuses `OutputScreen`-style line rendering)
- Footer: `[OK] Continue anyway  [BACK] Exit` (ERROR) or `[OK] Continue  [BACK] Exit` (WARN)

### Public interface

```python
class BootstrapScreen:
    done: bool        # True when bootstrap is complete and app can proceed
    aborted: bool     # True when user pressed BACK to exit

    def __init__(
        self,
        missing_required: list[Dependency],
        missing_optional: list[Dependency],
    ) -> None: ...

    def tick(self, dt: float) -> None:
        """Advance splash timer. Called each frame."""

    def on_key(self, key: str) -> None:
        """Handle UP/DOWN (scroll), OK (advance/override), BACK (abort)."""

    def render(self, draw: ScaledDraw, img: Image.Image, theme: Theme | None = None) -> None:
        """Draw current state to PIL image."""
```

## Integration — `main.py`

`registry.discover("tools")` is called **before** bootstrap so `collect_deps` has access to all tools.

```python
def _run_bootstrap(display, inputs, registry) -> bool:
    """Runs the bootstrap mini-loop. Returns False if user aborted."""
    missing_req, missing_opt = collect_deps(registry)
    screen = BootstrapScreen(missing_required=missing_req, missing_optional=missing_opt)

    TARGET_FPS = 30
    frame_time = 1.0 / TARGET_FPS

    while not screen.done and not screen.aborted:
        t0 = time.monotonic()
        for inp in inputs:
            key = inp.get_key()
            if key:
                screen.on_key(key)
        img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
        draw = ScaledDraw(img)
        screen.render(draw, img)
        display.show(img)
        screen.tick(frame_time)
        elapsed = time.monotonic() - t0
        sleep = frame_time - elapsed
        if sleep > 0:
            time.sleep(sleep)

    return not screen.aborted
```

`main()` calls `_run_bootstrap()` after `registry.discover()` and before `Shell(...)`. If it returns `False`, the process exits cleanly.

## Testing

- `test_dependency.py` — `collect_deps` with mock tools declaring deps; mock `shutil.which`
- `test_bootstrap_screen.py` — state transitions, `tick()` timer, `on_key()` for each state, `render()` smoke test (no exception)

## Non-goals

- No persistence of "skip bootstrap" preference
- No network checks during bootstrap
- No animation beyond static splash
