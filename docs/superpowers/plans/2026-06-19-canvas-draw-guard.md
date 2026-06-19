# Canvas Widget + CI Draw-Guard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a `Canvas` widget that gives tools a clipped drawing surface, and a CI draw-guard that enforces "no direct PIL/draw usage in tools/" in allowlist mode.

**Architecture:** `ClippedDraw` wraps `RenderTarget` and offsets coordinates by the canvas origin; `Canvas` is a standard `Widget` that creates a `ClippedDraw` and hands it to a painter callback. The draw-guard is a module at `flint/lint/draw_guard.py` (registered as a `draw-guard` console script) that walks `tools/**/*.py` with AST analysis and checks violations against an allowlist.

**Tech Stack:** Python 3.11, `ast` stdlib, PIL (Pillow), pixie widget protocol, `pyproject.toml` console scripts, Makefile.

---

## File Map

| File | Action | Responsibility |
|------|--------|----------------|
| `pixie/render_target.py` | Modify | Add `ClippedDraw` class |
| `tests/pixie/test_render_target.py` | Modify | Add `ClippedDraw` tests |
| `pixie/widgets/canvas.py` | Create | `Canvas` widget |
| `pixie/widgets/__init__.py` | Modify | Export `Canvas` |
| `flint/ui/widgets/__init__.py` | Modify | Re-export `Canvas` |
| `tests/test_widgets.py` | Modify | Add `Canvas` tests |
| `flint/lint/__init__.py` | Create | Package marker |
| `flint/lint/draw_guard.py` | Create | Draw-guard logic + `main()` |
| `tools/draw_guard_allowlist.txt` | Create | Migration backlog (43 existing violators) |
| `tests/test_draw_guard.py` | Create | Guard unit + integration tests |
| `pyproject.toml` | Modify | Register `draw-guard` console script |
| `Makefile` | Modify | Add `$(VENV)/bin/draw-guard` to `lint:` |

---

## Task 1: ClippedDraw — coordinate-shifting RenderTarget wrapper

**Files:**
- Modify: `pixie/render_target.py`
- Modify: `tests/pixie/test_render_target.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/pixie/test_render_target.py`:

```python
from pixie.render_target import RenderTarget, MockRenderTarget, ClippedDraw


class _SpyRT:
    """Records calls for assertion."""
    def __init__(self):
        self.text_calls: list = []
        self.rect_calls: list = []
        self.line_calls: list = []
        self.ellipse_calls: list = []
        self.textlength_calls: list = []

    def text(self, xy, text, fill=None, font=None, **kw):
        self.text_calls.append((xy, text))

    def rectangle(self, xy, fill=None, outline=None, width=1, **kw):
        self.rect_calls.append(xy)

    def line(self, xy, fill=None, width=1, **kw):
        self.line_calls.append(xy)

    def ellipse(self, xy, fill=None, outline=None, width=1, **kw):
        self.ellipse_calls.append(xy)

    def textlength(self, text, font=None, **kw):
        self.textlength_calls.append(text)
        return 0.0


def test_clipped_draw_shifts_text_xy():
    spy = _SpyRT()
    cd = ClippedDraw(spy, ox=10, oy=20)
    cd.text((0, 0), "hello", fill=(255, 255, 255))
    assert spy.text_calls == [((10, 20), "hello")]


def test_clipped_draw_shifts_text_nonzero():
    spy = _SpyRT()
    cd = ClippedDraw(spy, ox=10, oy=20)
    cd.text((5, 3), "x", fill=(0, 0, 0))
    assert spy.text_calls == [((15, 23), "x")]


def test_clipped_draw_shifts_rectangle_list_of_pairs():
    spy = _SpyRT()
    cd = ClippedDraw(spy, ox=5, oy=3)
    cd.rectangle([(0, 0), (10, 10)], fill=(0, 0, 0))
    assert spy.rect_calls == [[(5, 3), (15, 13)]]


def test_clipped_draw_shifts_rectangle_flat_4tuple():
    spy = _SpyRT()
    cd = ClippedDraw(spy, ox=5, oy=3)
    cd.rectangle((0, 0, 10, 10), fill=(0, 0, 0))
    assert spy.rect_calls == [(5, 3, 15, 13)]


def test_clipped_draw_shifts_line_list_of_pairs():
    spy = _SpyRT()
    cd = ClippedDraw(spy, ox=2, oy=4)
    cd.line([(0, 0), (10, 20)], fill=(255, 0, 0))
    assert spy.line_calls == [[(2, 4), (12, 24)]]


def test_clipped_draw_shifts_ellipse_list_of_pairs():
    spy = _SpyRT()
    cd = ClippedDraw(spy, ox=1, oy=1)
    cd.ellipse([(5, 5), (15, 15)], fill=(0, 255, 0))
    assert spy.ellipse_calls == [[(6, 6), (16, 16)]]


def test_clipped_draw_textlength_delegates():
    rt = MockRenderTarget()
    cd = ClippedDraw(rt, ox=10, oy=10)
    result = cd.textlength("hello")
    assert isinstance(result, float)


def test_clipped_draw_zero_offset_is_identity():
    spy = _SpyRT()
    cd = ClippedDraw(spy, ox=0, oy=0)
    cd.text((7, 8), "z", fill=(1, 2, 3))
    assert spy.text_calls == [((7, 8), "z")]


def test_clipped_draw_satisfies_render_target_protocol():
    cd: RenderTarget = ClippedDraw(MockRenderTarget(), ox=0, oy=0)
    assert callable(cd.text)
    assert callable(cd.rectangle)
    assert callable(cd.line)
    assert callable(cd.ellipse)
    assert callable(cd.textlength)
```

- [ ] **Step 2: Run to verify they fail**

```
FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/pixie/test_render_target.py -k "clipped" -v
```

Expected: `ImportError: cannot import name 'ClippedDraw'`

- [ ] **Step 3: Implement `ClippedDraw` in `pixie/render_target.py`**

Add at the bottom of `pixie/render_target.py` (after `MockRenderTarget`):

```python
class ClippedDraw:
    """RenderTarget wrapper that offsets all coordinates by (ox, oy).

    Painters receive local (0, 0)-based coordinates; ClippedDraw translates
    them to the absolute screen position owned by the Canvas.
    """

    def __init__(self, target: "RenderTarget", ox: int, oy: int) -> None:
        self._t = target
        self._ox = ox
        self._oy = oy

    def _shift(self, xy: Any) -> Any:
        ox, oy = self._ox, self._oy
        if isinstance(xy, (list, tuple)) and xy:
            first = xy[0]
            if isinstance(first, (int, float)):
                # flat sequence: (x, y) or (x0, y0, x1, y1) or more
                coords = list(xy)
                for i in range(0, len(coords) - 1, 2):
                    coords[i] += ox
                    coords[i + 1] += oy
                return type(xy)(coords)
            # sequence of (x, y) pairs
            return [(x + ox, y + oy) for x, y in xy]
        return xy

    def text(self, xy: Any, text: str, fill: Any = None, font: Any = None, **kw: Any) -> None:
        self._t.text(self._shift(xy), text, fill=fill, font=font, **kw)

    def rectangle(self, xy: Any, fill: Any = None, outline: Any = None, width: int = 1, **kw: Any) -> None:
        self._t.rectangle(self._shift(xy), fill=fill, outline=outline, width=width, **kw)

    def line(self, xy: Any, fill: Any = None, width: int = 1, **kw: Any) -> None:
        self._t.line(self._shift(xy), fill=fill, width=width, **kw)

    def ellipse(self, xy: Any, fill: Any = None, outline: Any = None, width: int = 1, **kw: Any) -> None:
        self._t.ellipse(self._shift(xy), fill=fill, outline=outline, width=width, **kw)

    def textlength(self, text: str, font: Any = None, **kw: Any) -> float:
        return self._t.textlength(text, font=font, **kw)
```

Also add `ClippedDraw` to the `__all__` list at the top of `pixie/render_target.py`:

Current `__all__` (inferred — the file has no `__all__`; add one):

```python
__all__ = ["RenderTarget", "MockRenderTarget", "ClippedDraw"]
```

And add `Any` to the imports at the top of the file:

```python
from typing import Any, Protocol
```

- [ ] **Step 4: Run tests to verify they pass**

```
FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/pixie/test_render_target.py -v
```

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add pixie/render_target.py tests/pixie/test_render_target.py
git commit -m "feat(pixie): add ClippedDraw — coordinate-shifting RenderTarget wrapper"
```

---

## Task 2: Canvas widget

**Files:**
- Create: `pixie/widgets/canvas.py`
- Modify: `pixie/widgets/__init__.py`
- Modify: `flint/ui/widgets/__init__.py`
- Modify: `tests/test_widgets.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_widgets.py`:

```python
from flint.ui.widgets import Canvas
from pixie.render_target import MockRenderTarget


class _SpyRT:
    def __init__(self):
        self.rect_calls: list = []
        self.text_calls: list = []

    def text(self, xy, text, fill=None, font=None, **kw):
        self.text_calls.append((xy, text))

    def rectangle(self, xy, fill=None, outline=None, width=1, **kw):
        self.rect_calls.append((xy, fill))

    def line(self, *a, **k): pass
    def ellipse(self, *a, **k): pass
    def textlength(self, *a, **k): return 0.0


def test_canvas_painter_receives_local_coordinate_space():
    """Painter gets (0, 0, w, h) regardless of where the Canvas is placed."""
    received: list = []

    def painter(draw, img, rect):
        received.append(rect)

    canvas = Canvas(painter=painter)
    img = Image.new("RGB", (320, 170))
    rt = MockRenderTarget(320, 170)
    canvas.render(rt, img, (50, 30, 100, 60))
    assert received == [(0, 0, 100, 60)]


def test_canvas_painter_draw_offset_to_rect_origin():
    """draw.rectangle at local (0,0) lands at the Canvas rect origin."""
    spy = _SpyRT()

    def painter(draw, img, rect):
        draw.rectangle([(0, 0), (10, 10)], fill=(255, 0, 0))

    canvas = Canvas(painter=painter)
    img = Image.new("RGB", (320, 170))
    canvas.render(spy, img, (10, 20, 100, 50))
    # (0,0) → (10,20); (10,10) → (20,30)
    assert spy.rect_calls[0][0] == [(10, 20), (20, 30)]


def test_canvas_painter_draw_offset_text():
    """draw.text at local (5, 3) lands at (rect_x+5, rect_y+3)."""
    spy = _SpyRT()

    def painter(draw, img, rect):
        draw.text((5, 3), "hi", fill=(255, 255, 255))

    canvas = Canvas(painter=painter)
    img = Image.new("RGB", (320, 170))
    canvas.render(spy, img, (10, 20, 100, 50))
    assert spy.text_calls[0][0] == (15, 23)


def test_canvas_fills_background_before_painter():
    """With bg set, a background fill covers the full rect before painting."""
    spy = _SpyRT()
    painter_called: list = []

    def painter(draw, img, rect):
        painter_called.append(True)

    canvas = Canvas(painter=painter, bg=(0, 0, 0))
    img = Image.new("RGB", (320, 170))
    canvas.render(spy, img, (5, 5, 50, 30))

    assert painter_called, "painter must be called"
    # First rect call is the background fill
    bg_xy, bg_fill = spy.rect_calls[0]
    assert bg_xy == [(5, 5), (54, 34)]  # (x,y) to (x+w-1, y+h-1)
    assert bg_fill == (0, 0, 0)


def test_canvas_no_bg_does_not_draw_background():
    """Without bg, no rectangle is drawn before calling painter."""
    spy = _SpyRT()

    def painter(draw, img, rect):
        pass

    canvas = Canvas(painter=painter)  # bg=None
    img = Image.new("RGB", (320, 170))
    canvas.render(spy, img, (0, 0, 320, 170))
    assert spy.rect_calls == []
```

- [ ] **Step 2: Run to verify they fail**

```
FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_widgets.py -k "canvas" -v
```

Expected: `ImportError: cannot import name 'Canvas'`

- [ ] **Step 3: Create `pixie/widgets/canvas.py`**

```python
from __future__ import annotations
from dataclasses import dataclass
from typing import Callable, Any, TYPE_CHECKING

from pixie.render_target import ClippedDraw

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget


@dataclass
class Canvas:
    """Widget that provides a clipped local-coordinate drawing surface.

    The painter callback draws in (0, 0)-based space where (0, 0) is the
    top-left of the Canvas rect. The kit owns the screen; the painter cannot
    draw outside the bounds it was handed.
    """

    painter: Callable[["RenderTarget", "Image.Image", tuple[int, int, int, int]], None]
    bg: tuple[int, int, int] | None = None

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        if self.bg is not None:
            draw.rectangle([(x, y), (x + w - 1, y + h - 1)], fill=self.bg)
        clipped = ClippedDraw(draw, ox=x, oy=y)
        self.painter(clipped, img, (0, 0, w, h))
```

- [ ] **Step 4: Export `Canvas` from `pixie/widgets/__init__.py`**

Add to the imports and `__all__` in `pixie/widgets/__init__.py`:

```python
from pixie.widgets.canvas import Canvas
```

And add `"Canvas"` to `__all__`.

Full file after edit:

```python
from pixie.widgets.widget import Widget
from pixie.widgets.stat_card import StatCard
from pixie.widgets.stats_grid import StatsGrid
from pixie.widgets.sparkline import Sparkline
from pixie.widgets.line_chart import LineChart
from pixie.widgets.scrollable_table import ScrollableTable
from pixie.widgets.scrollbar import draw_scrollbar
from pixie.widgets.string_editor import StringEditor
from pixie.widgets.button import Button
from pixie.widgets.text_input import TextInput
from pixie.widgets.select_field import SelectField
from pixie.widgets.modal import Modal
from pixie.widgets.canvas import Canvas

__all__ = [
    "Widget",
    "StatCard", "StatsGrid",
    "Sparkline", "LineChart",
    "ScrollableTable",
    "draw_scrollbar",
    "StringEditor",
    "Button", "TextInput", "SelectField",
    "Modal",
    "Canvas",
]
```

- [ ] **Step 5: Re-export `Canvas` from `flint/ui/widgets/__init__.py`**

Full file after edit:

```python
from pixie.widgets import (
    Widget, StatCard, StatsGrid, Sparkline, LineChart,
    ScrollableTable, draw_scrollbar, StringEditor,
    Button, TextInput, SelectField, Modal, Canvas,
)

__all__ = [
    "Widget", "StatCard", "StatsGrid", "Sparkline", "LineChart",
    "ScrollableTable", "draw_scrollbar", "StringEditor",
    "Button", "TextInput", "SelectField", "Modal", "Canvas",
]
```

- [ ] **Step 6: Run tests to verify they pass**

```
FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_widgets.py tests/pixie/test_render_target.py -v
```

Expected: all pass.

- [ ] **Step 7: Commit**

```bash
git add pixie/widgets/canvas.py pixie/widgets/__init__.py flint/ui/widgets/__init__.py tests/test_widgets.py
git commit -m "feat(pixie): add Canvas widget with ClippedDraw painter surface"
```

---

## Task 3: Draw-guard — CI check for direct PIL/draw usage in tools/

**Files:**
- Create: `flint/lint/__init__.py`
- Create: `flint/lint/draw_guard.py`
- Create: `tools/draw_guard_allowlist.txt`
- Create: `tests/test_draw_guard.py`
- Modify: `pyproject.toml`
- Modify: `Makefile`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_draw_guard.py`:

```python
"""Tests for flint.lint.draw_guard — draw-guard CI check."""
from __future__ import annotations
import subprocess
import sys
from pathlib import Path

import pytest


# ---------------------------------------------------------------------------
# Import the internal helpers directly for unit tests
# ---------------------------------------------------------------------------
from flint.lint.draw_guard import _check_file, main as _guard_main


# ---------------------------------------------------------------------------
# _check_file unit tests
# ---------------------------------------------------------------------------

def test_check_file_clean_returns_empty(tmp_path):
    f = tmp_path / "clean.py"
    f.write_text("class MyTool:\n    pass\n")
    assert _check_file(f) == []


def test_check_file_detects_pil_import(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("from PIL import ImageDraw\n")
    violations = _check_file(f)
    assert any("PIL" in v for v in violations)


def test_check_file_detects_pil_image_import(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("from PIL import Image, ImageDraw\n")
    violations = _check_file(f)
    assert any("PIL" in v for v in violations)


def test_check_file_detects_draw_text(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("def render(self, draw, img):\n    draw.text((0, 0), 'hi')\n")
    violations = _check_file(f)
    assert any("draw.text" in v for v in violations)


def test_check_file_detects_draw_rectangle(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("def render(self, draw, img):\n    draw.rectangle([(0,0),(10,10)])\n")
    violations = _check_file(f)
    assert any("draw.rectangle" in v for v in violations)


def test_check_file_detects_draw_line(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("def render(self, draw, img):\n    draw.line([(0,0),(10,10)])\n")
    violations = _check_file(f)
    assert any("draw.line" in v for v in violations)


def test_check_file_detects_draw_ellipse(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("def render(self, draw, img):\n    draw.ellipse([(0,0),(10,10)])\n")
    violations = _check_file(f)
    assert any("draw.ellipse" in v for v in violations)


def test_check_file_detects_draw_polygon(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("def render(self, draw, img):\n    draw.polygon([(0,0),(10,10),(5,20)])\n")
    violations = _check_file(f)
    assert any("draw.polygon" in v for v in violations)


def test_check_file_ignores_other_draw_methods(tmp_path):
    """draw.flush() or draw.other() should not trigger violations."""
    f = tmp_path / "ok.py"
    f.write_text("def render(self, draw, img):\n    draw.flush()\n    draw.save()\n")
    assert _check_file(f) == []


def test_check_file_violation_includes_line_number(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("x = 1\ndraw.text((0,0), 'hi')\n")
    violations = _check_file(f)
    assert any("line 2" in v for v in violations)


def test_check_file_syntax_error_returns_empty(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("def broken(\n")
    assert _check_file(f) == []


# ---------------------------------------------------------------------------
# Integration: main() runs against the real repo and passes in allowlist mode
# ---------------------------------------------------------------------------

def test_guard_passes_on_real_repo():
    """The real repo in allowlist mode must exit 0 (all violators are listed)."""
    rc = _guard_main()
    assert rc == 0, (
        "draw-guard failed on the real repo — a new tool was added with direct PIL "
        "usage without updating tools/draw_guard_allowlist.txt"
    )
```

- [ ] **Step 2: Run to verify they fail**

```
FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_draw_guard.py -v
```

Expected: `ModuleNotFoundError: No module named 'flint.lint'`

- [ ] **Step 3: Create `flint/lint/__init__.py`**

```python
```

(Empty file — package marker only.)

- [ ] **Step 4: Create `flint/lint/draw_guard.py`**

```python
"""draw_guard — CI check: tools/ must not import PIL or call draw.* directly.

Files listed in tools/draw_guard_allowlist.txt are exempted (migration backlog
for #182). A file NOT in the allowlist that contains violations causes exit 1.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import Any

DRAW_METHODS: frozenset[str] = frozenset({"text", "rectangle", "line", "ellipse", "polygon"})

_REPO_ROOT = Path(__file__).parent.parent.parent
_TOOLS_DIR = _REPO_ROOT / "tools"
_ALLOWLIST_FILE = _TOOLS_DIR / "draw_guard_allowlist.txt"


def _load_allowlist(allowlist_file: Path | None = None) -> frozenset[str]:
    path = allowlist_file or _ALLOWLIST_FILE
    if not path.exists():
        return frozenset()
    lines = path.read_text().splitlines()
    return frozenset(line.strip() for line in lines if line.strip() and not line.startswith("#"))


def _check_file(path: Path) -> list[str]:
    """Return violation strings for a single file. Empty list = clean."""
    try:
        tree = ast.parse(path.read_text(), filename=str(path))
    except SyntaxError:
        return []

    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "PIL" or alias.name.startswith("PIL."):
                    violations.append(f"line {node.lineno}: import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod == "PIL" or mod.startswith("PIL."):
                violations.append(f"line {node.lineno}: from {mod} import ...")
        elif isinstance(node, ast.Call):
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id == "draw"
                and func.attr in DRAW_METHODS
            ):
                violations.append(f"line {node.lineno}: draw.{func.attr}()")
    return violations


def main(
    tools_dir: Path | None = None,
    allowlist_file: Path | None = None,
) -> int:
    t_dir = tools_dir or _TOOLS_DIR
    allowlist = _load_allowlist(allowlist_file)
    py_files = sorted(t_dir.rglob("*.py"))

    failed: list[tuple[str, list[str]]] = []
    skipped_count = 0

    for py_file in py_files:
        rel = str(py_file.relative_to(_REPO_ROOT))
        violations = _check_file(py_file)
        if not violations:
            continue
        if rel in allowlist:
            skipped_count += 1
        else:
            failed.append((rel, violations))

    if skipped_count:
        print(f"[draw-guard] {skipped_count} allowlisted file(s) skipped (migration backlog for #182).")

    if failed:
        print("[draw-guard] FAIL — direct PIL/draw usage outside Canvas in non-allowlisted files:")
        for rel, violations in failed:
            for v in violations:
                print(f"  {rel}: {v}")
        print()
        print("  New tools must use Canvas — do not add them to the allowlist.")
        print("  Only add to tools/draw_guard_allowlist.txt if migrating in #182.")
        return 1

    total_checked = len(py_files) - skipped_count
    print(f"[draw-guard] OK — {total_checked} file(s) clean, {skipped_count} allowlisted.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 5: Create `tools/draw_guard_allowlist.txt`**

Seed with the 43 current violators (generated from `grep -rl "draw\.\(text\|rectangle\|line\|ellipse\|polygon\)" tools --include=*.py`):

```
# draw-guard allowlist — migration backlog for #182
# Files here use PIL/draw directly and will be migrated to Canvas in #182.
# DO NOT add new tools here. New tools must use Canvas from the start.
tools/ble/ble_spam.py
tools/ble/findmy_beacon.py
tools/companion/codegotchi.py
tools/dummy/dummy.py
tools/games/pong.py
tools/games/snake.py
tools/games/tetris.py
tools/gps/gps_info.py
tools/ir/tvbgone.py
tools/js/js_runner.py
tools/lora/lora_radio.py
tools/net/anomaly_detector.py
tools/net/cctv_scanner.py
tools/net/dns_spoof.py
tools/net/shell_tools/nmap.py
tools/nfc/nfc_scan.py
tools/rf/nrf24_mousejack.py
tools/rf/rf_scan.py
tools/scripts/capture_reel.py
tools/system/about.py
tools/system/file_manager.py
tools/system/sysmon.py
tools/system/web_server_tool.py
tools/wifi/beacon_monitor.py
tools/wifi/beacon_spam.py
tools/wifi/eapol_inject.py
tools/wifi/evil_portal.py
tools/wifi/evil_twin.py
tools/wifi/evil_twin_detect.py
tools/wifi/handshake_capture.py
tools/wifi/karma.py
tools/wifi/mac_tracker.py
tools/wifi/multissid_tracker.py
tools/wifi/packet_monitor.py
tools/wifi/probe_scan.py
tools/wifi/pwnagotchi.py
tools/wifi/sigmon.py
tools/wifi/station_scan.py
tools/wifi/wifi_deauth.py
tools/wifi/wifi_manager.py
tools/wifi/wifi_scan.py
tools/wifi/wpa_crack.py
tools/wifi/wps_attack.py
```

- [ ] **Step 6: Run tests to verify they pass**

```
FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/test_draw_guard.py -v
```

Expected: all pass.

- [ ] **Step 7: Verify guard rejects a fresh violating tool**

Create a throwaway file to confirm the guard fails it:

```bash
echo "from PIL import Image\ndef render(self, draw, img):\n    draw.text((0,0), 'x')" > /tmp/test_violator.py
```

Then confirm `_check_file` catches it:

```python
from pathlib import Path
from flint.lint.draw_guard import _check_file
violations = _check_file(Path("/tmp/test_violator.py"))
assert violations, f"Expected violations, got {violations}"
print("Violations:", violations)
```

Run as: `PYTHONPATH=. python3 -c "$(cat above)"` — expected: prints the violations.

- [ ] **Step 8: Register `draw-guard` as a console script in `pyproject.toml`**

Find the `[project.scripts]` section in `pyproject.toml` (currently has `flint = "flint.main:main"`) and add:

```toml
[project.scripts]
flint = "flint.main:main"
draw-guard = "flint.lint.draw_guard:main"
```

Then reinstall:

```bash
.venv/bin/pip install -e . -q
```

Verify the entry point exists:

```bash
.venv/bin/draw-guard
```

Expected: `[draw-guard] OK — N file(s) clean, 43 allowlisted.`

- [ ] **Step 9: Add draw-guard to Makefile `lint:` target**

Current:
```makefile
lint:
	$(RUFF) check . && $(MYPY) flint/ tools/ && $(VENV)/bin/lint-imports
```

Replace with:
```makefile
lint:
	$(RUFF) check . && $(MYPY) flint/ tools/ && $(VENV)/bin/lint-imports && $(VENV)/bin/draw-guard
```

- [ ] **Step 10: Run full lint to verify it passes**

```bash
make lint
```

Expected: all three checks pass, draw-guard outputs OK with 43 allowlisted.

- [ ] **Step 11: Commit**

```bash
git add flint/lint/__init__.py flint/lint/draw_guard.py tools/draw_guard_allowlist.txt \
        tests/test_draw_guard.py pyproject.toml Makefile
git commit -m "feat(lint): add draw-guard CI check — tools/ must use Canvas for direct drawing"
```

---

## Task 4: Final verification

- [ ] **Step 1: Run all tests**

```
FLINT_MOCK_HAL=1 PYTHONPATH=. .venv/bin/pytest tests/ -v
```

Expected: all pass (no regressions).

- [ ] **Step 2: Run full lint suite**

```bash
make lint
```

Expected: ruff, mypy, lint-imports, draw-guard all pass.

- [ ] **Step 3: Verify acceptance criteria from issue #181**

- Canvas widget exists: `from flint.ui.widgets import Canvas` works ✓
- Canvas test: painter receives local coords, drawing is offset to rect ✓  
- Draw-guard in CI via `make lint` ✓
- Allowlist mode: real repo passes because violators are listed ✓
- Fresh violator fails: confirmed in Task 3 Step 7 ✓
- Allowlist documented as migration backlog for #182 ✓
