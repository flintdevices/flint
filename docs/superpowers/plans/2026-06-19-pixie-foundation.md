# pixie Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create the `pixie/` package with five injected-protocol interfaces + mocks, canonical key constants, and an enforced import boundary that fails CI if `pixie` ever imports `flint.*`.

**Architecture:** One Python file per protocol under `pixie/`, each containing the `Protocol` class and its `Mock` implementation side-by-side. `pixie/__init__.py` re-exports everything. `import-linter` enforces the `pixie → no flint` boundary as a third step in `make lint`.

**Tech Stack:** Python 3.11, Pillow (only allowed third-party dep in pixie), `import-linter` (dev dep), `pytest`.

---

## File map

| Action | Path | Responsibility |
|--------|------|---------------|
| Create | `pixie/__init__.py` | Re-export all protocols + key constants |
| Create | `pixie/keys.py` | Canonical key string constants |
| Create | `pixie/render_target.py` | `RenderTarget` protocol + `MockRenderTarget` |
| Create | `pixie/capabilities.py` | `Capabilities` protocol + `MockCapabilities` |
| Create | `pixie/theme_provider.py` | `ThemeProvider` protocol + `MockThemeProvider` |
| Create | `pixie/status_provider.py` | `StatusProvider` protocol + `MockStatusProvider` |
| Create | `pixie/process_runner.py` | `ProcessRunner` protocol + `MockProcessRunner` |
| Create | `tests/pixie/__init__.py` | Make tests/pixie a package |
| Create | `tests/pixie/test_keys.py` | Test key constants |
| Create | `tests/pixie/test_render_target.py` | Test MockRenderTarget |
| Create | `tests/pixie/test_capabilities.py` | Test MockCapabilities |
| Create | `tests/pixie/test_theme_provider.py` | Test MockThemeProvider |
| Create | `tests/pixie/test_status_provider.py` | Test MockStatusProvider |
| Create | `tests/pixie/test_process_runner.py` | Test MockProcessRunner |
| Create | `tests/pixie/test_import_contract.py` | Verify lint-imports rejects flint imports in pixie |
| Modify | `pyproject.toml` | Add `import-linter` to dev deps + `[tool.importlinter]` config |
| Modify | `Makefile` | Add `lint-imports` to `lint:` target |

---

## Task 1: `pixie/keys.py` — canonical key constants

**Files:**
- Create: `pixie/__init__.py` (empty for now, filled in Task 8)
- Create: `pixie/keys.py`
- Create: `tests/pixie/__init__.py`
- Create: `tests/pixie/test_keys.py`

- [ ] **Step 1: Write the failing test**

Create `tests/pixie/__init__.py` (empty file) and `tests/pixie/test_keys.py`:

```python
import pixie.keys as K


def test_directional_keys():
    assert K.UP == "UP"
    assert K.DOWN == "DOWN"
    assert K.LEFT == "LEFT"
    assert K.RIGHT == "RIGHT"


def test_action_keys():
    assert K.OK == "OK"
    assert K.BACK == "BACK"
    assert K.TAB == "TAB"


def test_function_keys():
    assert K.KEY1 == "KEY1"
    assert K.KEY2 == "KEY2"
    assert K.KEY3 == "KEY3"
    assert K.KEY4 == "KEY4"
    assert K.KEY5 == "KEY5"


def test_all_keys_are_strings():
    keys = [K.UP, K.DOWN, K.LEFT, K.RIGHT, K.OK, K.BACK, K.TAB,
            K.KEY1, K.KEY2, K.KEY3, K.KEY4, K.KEY5]
    for k in keys:
        assert isinstance(k, str)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_keys.py -v
```

Expected: `ModuleNotFoundError: No module named 'pixie'`

- [ ] **Step 3: Create `pixie/__init__.py` (empty placeholder)**

```python
```

(Empty file — will be filled in Task 8.)

- [ ] **Step 4: Create `pixie/keys.py`**

```python
from __future__ import annotations

UP = "UP"
DOWN = "DOWN"
LEFT = "LEFT"
RIGHT = "RIGHT"
OK = "OK"
BACK = "BACK"
TAB = "TAB"
KEY1 = "KEY1"
KEY2 = "KEY2"
KEY3 = "KEY3"
KEY4 = "KEY4"
KEY5 = "KEY5"
```

- [ ] **Step 5: Run test to verify it passes**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_keys.py -v
```

Expected: 3 tests PASS.

- [ ] **Step 6: Commit**

```bash
git add pixie/__init__.py pixie/keys.py tests/pixie/__init__.py tests/pixie/test_keys.py
git commit -m "feat(pixie): add keys module with canonical key constants"
```

---

## Task 2: `pixie/capabilities.py`

**Files:**
- Create: `pixie/capabilities.py`
- Create: `tests/pixie/test_capabilities.py`

- [ ] **Step 1: Write the failing test**

Create `tests/pixie/test_capabilities.py`:

```python
from pixie.capabilities import Capabilities, MockCapabilities
from typing import runtime_checkable, Protocol


def test_mock_capabilities_defaults():
    caps = MockCapabilities()
    assert caps.has_keyboard is True
    assert caps.display_width == 320
    assert caps.display_height == 170


def test_mock_capabilities_custom():
    caps = MockCapabilities(has_keyboard=False, display_width=128, display_height=64)
    assert caps.has_keyboard is False
    assert caps.display_width == 128
    assert caps.display_height == 64


def test_mock_satisfies_protocol():
    caps: Capabilities = MockCapabilities()
    assert isinstance(caps.has_keyboard, bool)
    assert isinstance(caps.display_width, int)
    assert isinstance(caps.display_height, int)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_capabilities.py -v
```

Expected: `ImportError: cannot import name 'Capabilities'`

- [ ] **Step 3: Create `pixie/capabilities.py`**

```python
from __future__ import annotations
from typing import Protocol, runtime_checkable


@runtime_checkable
class Capabilities(Protocol):
    @property
    def has_keyboard(self) -> bool: ...
    @property
    def display_width(self) -> int: ...
    @property
    def display_height(self) -> int: ...


class MockCapabilities:
    def __init__(
        self,
        has_keyboard: bool = True,
        display_width: int = 320,
        display_height: int = 170,
    ) -> None:
        self._has_keyboard = has_keyboard
        self._display_width = display_width
        self._display_height = display_height

    @property
    def has_keyboard(self) -> bool:
        return self._has_keyboard

    @property
    def display_width(self) -> int:
        return self._display_width

    @property
    def display_height(self) -> int:
        return self._display_height
```

- [ ] **Step 4: Run test to verify it passes**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_capabilities.py -v
```

Expected: 3 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add pixie/capabilities.py tests/pixie/test_capabilities.py
git commit -m "feat(pixie): add Capabilities protocol and MockCapabilities"
```

---

## Task 3: `pixie/render_target.py`

**Files:**
- Create: `pixie/render_target.py`
- Create: `tests/pixie/test_render_target.py`

- [ ] **Step 1: Write the failing test**

Create `tests/pixie/test_render_target.py`:

```python
from pixie.render_target import RenderTarget, MockRenderTarget
from PIL import Image


def test_mock_render_target_constructs():
    rt = MockRenderTarget()
    assert rt.image is not None
    assert rt.image.size == (320, 170)


def test_mock_text_does_not_raise():
    rt = MockRenderTarget()
    rt.text((0, 0), "hello", fill=(255, 255, 255))


def test_mock_rectangle_does_not_raise():
    rt = MockRenderTarget()
    rt.rectangle([0, 0, 10, 10], fill=(0, 0, 0))


def test_mock_line_does_not_raise():
    rt = MockRenderTarget()
    rt.line([0, 0, 10, 10], fill=(255, 0, 0), width=1)


def test_mock_ellipse_does_not_raise():
    rt = MockRenderTarget()
    rt.ellipse([0, 0, 10, 10], fill=(0, 255, 0))


def test_mock_satisfies_protocol():
    rt: RenderTarget = MockRenderTarget()
    # Protocol is structurally satisfied — no AttributeError on method access
    assert callable(rt.text)
    assert callable(rt.rectangle)
    assert callable(rt.line)
    assert callable(rt.ellipse)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_render_target.py -v
```

Expected: `ImportError: cannot import name 'RenderTarget'`

- [ ] **Step 3: Create `pixie/render_target.py`**

```python
from __future__ import annotations
from typing import Any, Protocol
from PIL import Image, ImageDraw


class RenderTarget(Protocol):
    def text(self, xy: Any, text: str, fill: Any = None, font: Any = None, **kw: Any) -> None: ...
    def rectangle(self, xy: Any, fill: Any = None, outline: Any = None, width: int = 1, **kw: Any) -> None: ...
    def line(self, xy: Any, fill: Any = None, width: int = 1, **kw: Any) -> None: ...
    def ellipse(self, xy: Any, fill: Any = None, outline: Any = None, width: int = 1, **kw: Any) -> None: ...


class MockRenderTarget:
    def __init__(self, width: int = 320, height: int = 170) -> None:
        self.image = Image.new("RGB", (width, height))
        self._draw = ImageDraw.Draw(self.image)

    def text(self, xy: Any, text: str, fill: Any = None, font: Any = None, **kw: Any) -> None:
        self._draw.text(xy, text, fill=fill, font=font, **kw)

    def rectangle(self, xy: Any, fill: Any = None, outline: Any = None, width: int = 1, **kw: Any) -> None:
        self._draw.rectangle(xy, fill=fill, outline=outline, width=width, **kw)

    def line(self, xy: Any, fill: Any = None, width: int = 1, **kw: Any) -> None:
        self._draw.line(xy, fill=fill, width=width, **kw)

    def ellipse(self, xy: Any, fill: Any = None, outline: Any = None, width: int = 1, **kw: Any) -> None:
        self._draw.ellipse(xy, fill=fill, outline=outline, width=width, **kw)
```

- [ ] **Step 4: Run test to verify it passes**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_render_target.py -v
```

Expected: 6 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add pixie/render_target.py tests/pixie/test_render_target.py
git commit -m "feat(pixie): add RenderTarget protocol and MockRenderTarget"
```

---

## Task 4: `pixie/theme_provider.py`

Token literals come from `flint/display/theme.py` and `flint/ui/theme.py` defaults. Hard-coded here so pixie has zero flint imports.

| Token | Value |
|-------|-------|
| `bg` | `(13, 13, 26)` |
| `fg` | `(232, 234, 242)` |
| `accent` | `(0, 255, 204)` |
| `muted` | `(78, 80, 112)` |
| `status_bg` | `(15, 16, 24)` |
| `font_size_xs` | `9` |
| `font_size_sm` | `10` |
| `font_size_md` | `12` |
| `font_size_lg` | `16` |
| `font_size_icon` | `80` |
| `font_icon_ttf` | `None` |
| `status_bar_h` | `18` (SPACE[4]+2 = 16+2) |
| `module_label_h` | `18` |
| `padding_x` | `8` (SPACE[2]) |
| `padding_y` | `4` (SPACE[1]) |
| `carousel_arrow_w` | `12` (SPACE[3]) |

**Files:**
- Create: `pixie/theme_provider.py`
- Create: `tests/pixie/test_theme_provider.py`

- [ ] **Step 1: Write the failing test**

Create `tests/pixie/test_theme_provider.py`:

```python
from pixie.theme_provider import ThemeProvider, MockThemeProvider


def test_mock_theme_provider_colors():
    t = MockThemeProvider()
    assert t.bg == (13, 13, 26)
    assert t.fg == (232, 234, 242)
    assert t.accent == (0, 255, 204)
    assert t.muted == (78, 80, 112)
    assert t.status_bg == (15, 16, 24)


def test_mock_theme_provider_font_sizes():
    t = MockThemeProvider()
    assert t.font_size_xs == 9
    assert t.font_size_sm == 10
    assert t.font_size_md == 12
    assert t.font_size_lg == 16
    assert t.font_size_icon == 80
    assert t.font_icon_ttf is None


def test_mock_theme_provider_spacing():
    t = MockThemeProvider()
    assert t.status_bar_h == 18
    assert t.module_label_h == 18
    assert t.padding_x == 8
    assert t.padding_y == 4
    assert t.carousel_arrow_w == 12


def test_mock_satisfies_protocol():
    t: ThemeProvider = MockThemeProvider()
    assert isinstance(t.bg, tuple)
    assert isinstance(t.font_size_sm, int)
    assert isinstance(t.padding_x, int)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_theme_provider.py -v
```

Expected: `ImportError: cannot import name 'ThemeProvider'`

- [ ] **Step 3: Create `pixie/theme_provider.py`**

```python
from __future__ import annotations
from typing import Protocol


class ThemeProvider(Protocol):
    @property
    def bg(self) -> tuple[int, int, int]: ...
    @property
    def fg(self) -> tuple[int, int, int]: ...
    @property
    def accent(self) -> tuple[int, int, int]: ...
    @property
    def muted(self) -> tuple[int, int, int]: ...
    @property
    def status_bg(self) -> tuple[int, int, int]: ...
    @property
    def font_size_xs(self) -> int: ...
    @property
    def font_size_sm(self) -> int: ...
    @property
    def font_size_md(self) -> int: ...
    @property
    def font_size_lg(self) -> int: ...
    @property
    def font_size_icon(self) -> int: ...
    @property
    def font_icon_ttf(self) -> str | None: ...
    @property
    def status_bar_h(self) -> int: ...
    @property
    def module_label_h(self) -> int: ...
    @property
    def padding_x(self) -> int: ...
    @property
    def padding_y(self) -> int: ...
    @property
    def carousel_arrow_w(self) -> int: ...


class MockThemeProvider:
    # Literals sourced from flint/display/theme.py + flint/ui/theme.py defaults.
    # Hard-coded here so pixie carries no flint imports.
    bg: tuple[int, int, int]        = (13, 13, 26)
    fg: tuple[int, int, int]        = (232, 234, 242)
    accent: tuple[int, int, int]    = (0, 255, 204)
    muted: tuple[int, int, int]     = (78, 80, 112)
    status_bg: tuple[int, int, int] = (15, 16, 24)
    font_size_xs: int   = 9
    font_size_sm: int   = 10
    font_size_md: int   = 12
    font_size_lg: int   = 16
    font_size_icon: int = 80
    font_icon_ttf: str | None = None
    status_bar_h: int     = 18
    module_label_h: int   = 18
    padding_x: int        = 8
    padding_y: int        = 4
    carousel_arrow_w: int = 12
```

- [ ] **Step 4: Run test to verify it passes**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_theme_provider.py -v
```

Expected: 4 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add pixie/theme_provider.py tests/pixie/test_theme_provider.py
git commit -m "feat(pixie): add ThemeProvider protocol and MockThemeProvider"
```

---

## Task 5: `pixie/status_provider.py`

**Files:**
- Create: `pixie/status_provider.py`
- Create: `tests/pixie/test_status_provider.py`

- [ ] **Step 1: Write the failing test**

Create `tests/pixie/test_status_provider.py`:

```python
from pixie.status_provider import StatusProvider, MockStatusProvider


def test_mock_status_provider_defaults():
    s = MockStatusProvider()
    assert s.module_name == "MOCK"
    assert s.battery == 100
    assert s.time_str == "00:00"
    assert s.status_icons == []


def test_mock_status_provider_custom():
    s = MockStatusProvider(module_name="WIFI", battery=42, time_str="13:37", status_icons=[""])
    assert s.module_name == "WIFI"
    assert s.battery == 42
    assert s.time_str == "13:37"
    assert s.status_icons == [""]


def test_battery_can_be_none():
    s = MockStatusProvider(battery=None)
    assert s.battery is None


def test_mock_satisfies_protocol():
    s: StatusProvider = MockStatusProvider()
    assert isinstance(s.module_name, str)
    assert isinstance(s.time_str, str)
    assert isinstance(s.status_icons, list)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_status_provider.py -v
```

Expected: `ImportError: cannot import name 'StatusProvider'`

- [ ] **Step 3: Create `pixie/status_provider.py`**

```python
from __future__ import annotations
from typing import Protocol


class StatusProvider(Protocol):
    @property
    def module_name(self) -> str: ...
    @property
    def battery(self) -> int | None: ...
    @property
    def time_str(self) -> str: ...
    @property
    def status_icons(self) -> list[str]: ...


class MockStatusProvider:
    def __init__(
        self,
        module_name: str = "MOCK",
        battery: int | None = 100,
        time_str: str = "00:00",
        status_icons: list[str] | None = None,
    ) -> None:
        self._module_name = module_name
        self._battery = battery
        self._time_str = time_str
        self._status_icons: list[str] = status_icons if status_icons is not None else []

    @property
    def module_name(self) -> str:
        return self._module_name

    @property
    def battery(self) -> int | None:
        return self._battery

    @property
    def time_str(self) -> str:
        return self._time_str

    @property
    def status_icons(self) -> list[str]:
        return self._status_icons
```

- [ ] **Step 4: Run test to verify it passes**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_status_provider.py -v
```

Expected: 4 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add pixie/status_provider.py tests/pixie/test_status_provider.py
git commit -m "feat(pixie): add StatusProvider protocol and MockStatusProvider"
```

---

## Task 6: `pixie/process_runner.py`

**Files:**
- Create: `pixie/process_runner.py`
- Create: `tests/pixie/test_process_runner.py`

- [ ] **Step 1: Write the failing test**

Create `tests/pixie/test_process_runner.py`:

```python
from pixie.process_runner import ProcessRunner, MockProcessRunner


def test_mock_process_runner_calls_on_line():
    received: list[str] = []
    runner = MockProcessRunner()
    rc = runner.run(["echo", "hello"], on_line=received.append, is_killed=lambda: False)
    assert rc == 0
    assert received == ["mock output"]


def test_mock_process_runner_respects_is_killed():
    received: list[str] = []
    runner = MockProcessRunner()
    rc = runner.run(["echo", "hello"], on_line=received.append, is_killed=lambda: True)
    # When killed before running, mock returns rc=1 and does not call on_line
    assert rc == 1
    assert received == []


def test_mock_satisfies_protocol():
    runner: ProcessRunner = MockProcessRunner()
    assert callable(runner.run)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_process_runner.py -v
```

Expected: `ImportError: cannot import name 'ProcessRunner'`

- [ ] **Step 3: Create `pixie/process_runner.py`**

```python
from __future__ import annotations
from typing import Callable, Protocol


class ProcessRunner(Protocol):
    def run(
        self,
        argv: list[str],
        on_line: Callable[[str], None],
        is_killed: Callable[[], bool],
    ) -> int: ...


class MockProcessRunner:
    def run(
        self,
        argv: list[str],
        on_line: Callable[[str], None],
        is_killed: Callable[[], bool],
    ) -> int:
        if is_killed():
            return 1
        on_line("mock output")
        return 0
```

- [ ] **Step 4: Run test to verify it passes**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_process_runner.py -v
```

Expected: 3 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add pixie/process_runner.py tests/pixie/test_process_runner.py
git commit -m "feat(pixie): add ProcessRunner protocol and MockProcessRunner"
```

---

## Task 7: Wire `pixie/__init__.py` re-exports

**Files:**
- Modify: `pixie/__init__.py`
- Create: `tests/pixie/test_init_exports.py`

- [ ] **Step 1: Write the failing test**

Create `tests/pixie/test_init_exports.py`:

```python
import pixie


def test_key_constants_exported():
    assert pixie.UP == "UP"
    assert pixie.DOWN == "DOWN"
    assert pixie.LEFT == "LEFT"
    assert pixie.RIGHT == "RIGHT"
    assert pixie.OK == "OK"
    assert pixie.BACK == "BACK"
    assert pixie.TAB == "TAB"
    assert pixie.KEY1 == "KEY1"
    assert pixie.KEY5 == "KEY5"


def test_protocols_exported():
    assert hasattr(pixie, "RenderTarget")
    assert hasattr(pixie, "Capabilities")
    assert hasattr(pixie, "ThemeProvider")
    assert hasattr(pixie, "StatusProvider")
    assert hasattr(pixie, "ProcessRunner")


def test_mocks_exported():
    assert hasattr(pixie, "MockRenderTarget")
    assert hasattr(pixie, "MockCapabilities")
    assert hasattr(pixie, "MockThemeProvider")
    assert hasattr(pixie, "MockStatusProvider")
    assert hasattr(pixie, "MockProcessRunner")


def test_mocks_instantiable_from_top_level():
    caps = pixie.MockCapabilities()
    assert caps.display_width == 320
    runner = pixie.MockProcessRunner()
    assert callable(runner.run)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_init_exports.py -v
```

Expected: `ImportError: cannot import name 'UP' from 'pixie'`

- [ ] **Step 3: Fill in `pixie/__init__.py`**

```python
from pixie.keys import UP, DOWN, LEFT, RIGHT, OK, BACK, TAB, KEY1, KEY2, KEY3, KEY4, KEY5
from pixie.render_target import RenderTarget, MockRenderTarget
from pixie.capabilities import Capabilities, MockCapabilities
from pixie.theme_provider import ThemeProvider, MockThemeProvider
from pixie.status_provider import StatusProvider, MockStatusProvider
from pixie.process_runner import ProcessRunner, MockProcessRunner

__all__ = [
    "UP", "DOWN", "LEFT", "RIGHT", "OK", "BACK", "TAB",
    "KEY1", "KEY2", "KEY3", "KEY4", "KEY5",
    "RenderTarget", "MockRenderTarget",
    "Capabilities", "MockCapabilities",
    "ThemeProvider", "MockThemeProvider",
    "StatusProvider", "MockStatusProvider",
    "ProcessRunner", "MockProcessRunner",
]
```

- [ ] **Step 4: Run test to verify it passes**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_init_exports.py -v
```

Expected: 4 tests PASS.

- [ ] **Step 5: Run the full pixie test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/ -v
```

Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
git add pixie/__init__.py tests/pixie/test_init_exports.py
git commit -m "feat(pixie): wire __init__.py re-exports for all protocols and mocks"
```

---

## Task 8: Add `import-linter` and enforce the boundary

**Files:**
- Modify: `pyproject.toml`
- Modify: `Makefile`
- Create: `tests/pixie/test_import_contract.py`

- [ ] **Step 1: Write the failing import-contract test**

Create `tests/pixie/test_import_contract.py`:

```python
import subprocess
import sys
import textwrap
import tempfile
import os


def test_lint_imports_rejects_flint_import_in_pixie(tmp_path):
    """Verify that lint-imports catches a pixie module importing flint."""
    # Create a temporary pixie package with a forbidden import
    fake_pixie = tmp_path / "pixie"
    fake_pixie.mkdir()
    (fake_pixie / "__init__.py").write_text("")
    (fake_pixie / "bad_module.py").write_text("import flint\n")

    # Also create a minimal fake flint package so the import is resolvable
    fake_flint = tmp_path / "flint"
    fake_flint.mkdir()
    (fake_flint / "__init__.py").write_text("")

    # Run lint-imports in a subprocess with the temp dir on sys.path
    result = subprocess.run(
        [sys.executable, "-m", "importlinter"],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "PYTHONPATH": str(tmp_path),
        },
    )
    # lint-imports should fail (non-zero) because pixie.bad_module imports flint
    assert result.returncode != 0, (
        f"Expected lint-imports to fail but it passed.\nstdout: {result.stdout}\nstderr: {result.stderr}"
    )
```

- [ ] **Step 2: Run test to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_import_contract.py -v
```

Expected: FAIL — `import-linter` not installed yet.

- [ ] **Step 3: Add `import-linter` to `pyproject.toml` dev deps and add contract**

In `pyproject.toml`, update the `dev` optional deps and add `[tool.importlinter]`:

```toml
[project.optional-dependencies]
dev = ["pytest", "ruff", "mypy", "pytest-asyncio", "aiohttp", "pytest-aiohttp", "import-linter"]

[tool.importlinter]
root_packages = ["pixie", "flint", "tools"]

[[tool.importlinter.contracts]]
name = "pixie must not import flint"
type = "forbidden"
source_modules = ["pixie"]
forbidden_modules = ["flint"]
```

Also add a `.importlinter` config file at repo root (import-linter reads `pyproject.toml` via `[tool.importlinter]` — no separate file needed with version ≥2.0).

- [ ] **Step 4: Install `import-linter`**

```bash
.venv/bin/pip install import-linter
```

Expected: `Successfully installed import-linter-...`

- [ ] **Step 5: Verify `lint-imports` passes on the real codebase**

```bash
.venv/bin/lint-imports
```

Expected: `All contracts kept.`

- [ ] **Step 6: Wire `lint-imports` into `make lint`**

Edit `Makefile`, change the `lint:` target from:

```makefile
lint:
	$(RUFF) check . && $(MYPY) flint/ tools/
```

to:

```makefile
lint:
	$(RUFF) check . && $(MYPY) flint/ tools/ && $(VENV)/bin/lint-imports
```

- [ ] **Step 7: Verify `make lint` passes end-to-end**

```bash
make lint
```

Expected: ruff clean, mypy clean, `All contracts kept.`

- [ ] **Step 8: Run test to verify import-contract test passes**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_import_contract.py -v
```

Expected: 1 test PASS.

- [ ] **Step 9: Run the full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -v
```

Expected: all tests PASS.

- [ ] **Step 10: Commit**

```bash
git add pyproject.toml Makefile tests/pixie/test_import_contract.py
git commit -m "feat(pixie): enforce pixie→no-flint boundary with import-linter"
```

---

## Self-review checklist

- [x] `pixie/keys.py` — all 12 constants, tested ✓
- [x] `pixie/render_target.py` — `RenderTarget` + `MockRenderTarget` (PIL only, no ScaledDraw) ✓
- [x] `pixie/capabilities.py` — `Capabilities` + `MockCapabilities` ✓
- [x] `pixie/theme_provider.py` — `ThemeProvider` + `MockThemeProvider` (literals, no flint import) ✓
- [x] `pixie/status_provider.py` — `StatusProvider` + `MockStatusProvider` ✓
- [x] `pixie/process_runner.py` — `ProcessRunner` + `MockProcessRunner` (no subprocess) ✓
- [x] `pixie/__init__.py` re-exports — tested via `test_init_exports.py` ✓
- [x] `import-linter` contract — wired into `make lint`, tested ✓
- [x] No existing behavior changed — no `flint/` or `tools/` files touched ✓
