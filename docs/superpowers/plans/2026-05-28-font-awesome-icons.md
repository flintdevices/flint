# Font Awesome Icons & Icon Ownership Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace Unicode symbol icons with Font Awesome 6 Free Solid glyphs using dual-font rendering, and move icon ownership from external dicts in `shell.py` into each tool class and a dedicated categories module.

**Architecture:** Add a separate icon font loader in `flint/display/theme.py` that discovers `fa-solid-900.ttf` from `flint/assets/fonts/`; the carousel calls this loader for icon glyphs and the existing loader for labels. A new `flint/shell/categories.py` holds category fallback icons; `shell.py` drops both dicts and delegates to it. Every tool class gains an `icon = "\uf..."` attribute.

**Tech Stack:** Python 3, Pillow (PIL ImageFont/ImageDraw), Font Awesome 6 Free Solid (OFL-1.1 TTF), pytest.

---

## File Map

| File | Action | Responsibility |
|------|--------|---------------|
| `flint/assets/fonts/fa-solid-900.ttf` | Create (binary) | FA6 Free Solid icon font |
| `flint/assets/fonts/README.md` | Create | License attribution |
| `flint/display/theme.py` | Modify | Add `_ICON_TTF_PATH`, `load_icon_font(px)` |
| `flint/ui/theme.py` | Modify | Add `font_icon_ttf: str \| None = None` field |
| `flint/ui/carousel.py` | Modify | Use `load_icon_font` for icon glyph rendering |
| `flint/shell/categories.py` | Create | `CATEGORY_ICONS: dict[str, str]` |
| `flint/shell/shell.py` | Modify | Remove old dicts, delegate to `categories.py` |
| `tools/dummy/dummy.py` | Modify | Add `icon = ""` |
| `tools/system/web_server_tool.py` | Modify | Add `icon = ""` |
| `tools/wifi/wifi_scan.py` | Modify | Add `icon = ""` |
| `tools/wifi/wifi_deauth.py` | Modify | Add `icon = ""` |
| `tools/wifi/aireplay_ng.py` | Modify | Add `icon = ""` |
| `tools/wifi/airmon_ng.py` | Modify | Add `icon = ""` |
| `tools/wifi/airodump_ng.py` | Modify | Add `icon = ""` |
| `tools/wifi/bettercap.py` | Modify | Add `icon = ""` |
| `tools/wifi/iw.py` | Modify | Add `icon = ""` |
| `tools/wifi/kismet.py` | Modify | Add `icon = ""` |
| `tools/wifi/nmcli.py` | Modify | Add `icon = ""` |
| `tools/wifi/wavemon.py` | Modify | Add `icon = ""` |
| `tools/net/ping.py` | Modify | Add `icon = ""` |
| `tools/net/fping.py` | Modify | Add `icon = ""` |
| `tools/net/traceroute.py` | Modify | Add `icon = ""` |
| `tools/net/tracepath.py` | Modify | Add `icon = ""` |
| `tools/net/mtr.py` | Modify | Add `icon = ""` |
| `tools/net/nmap.py` | Modify | Add `icon = ""` |
| `tools/net/masscan.py` | Modify | Add `icon = ""` |
| `tools/net/arp_scan.py` | Modify | Add `icon = ""` |
| `tools/net/nbtscan.py` | Modify | Add `icon = ""` |
| `tools/net/curl.py` | Modify | Add `icon = ""` |
| `tools/net/wget.py` | Modify | Add `icon = ""` |
| `tools/net/whois.py` | Modify | Add `icon = ""` |
| `tools/net/dig.py` | Modify | Add `icon = ""` |
| `tools/net/nslookup.py` | Modify | Add `icon = ""` |
| `tools/net/nc.py` | Modify | Add `icon = ""` |
| `tools/net/socat.py` | Modify | Add `icon = ""` |
| `tools/net/avahi_browse.py` | Modify | Add `icon = ""` |
| `tools/ble/bleah.py` | Modify | Add `icon = ""` |
| `tools/ble/bluetoothctl.py` | Modify | Add `icon = ""` |
| `tools/ble/btmon.py` | Modify | Add `icon = ""` |
| `tools/ble/gatttool.py` | Modify | Add `icon = ""` |
| `tools/ble/ubertooth.py` | Modify | Add `icon = ""` |
| `tests/test_theme.py` | Modify | Add `load_icon_font` tests |
| `tests/test_shell.py` | Modify | Add `categories.py` import test |

---

### Task 1: Commit Font Awesome 6 Free Solid TTF

**Files:**
- Create: `flint/assets/fonts/fa-solid-900.ttf`
- Create: `flint/assets/fonts/README.md`

- [ ] **Step 1: Download the TTF**

```bash
mkdir -p flint/assets/fonts
curl -L \
  "https://github.com/FortAwesome/Font-Awesome/raw/6.x/webfonts/fa-solid-900.ttf" \
  -o flint/assets/fonts/fa-solid-900.ttf
```

Expected: file is ~400 KB, binary TTF.

- [ ] **Step 2: Create license attribution**

Create `flint/assets/fonts/README.md` with this content:

```markdown
# Fonts

## Font Awesome 6 Free — Solid

- File: `fa-solid-900.ttf`
- License: SIL Open Font License 1.1 (OFL-1.1)
- Source: https://fontawesome.com
- Copyright: Fonticons, Inc.

Font Awesome Free is free, open source, and GPL friendly. You can use it for
commercial projects, open source projects, or really almost whatever you want.
Full Font Awesome Free license: https://fontawesome.com/license/free
```

- [ ] **Step 3: Verify the TTF is a valid font**

```bash
python3 -c "
from PIL import ImageFont
f = ImageFont.truetype('flint/assets/fonts/fa-solid-900.ttf', 32)
print('OK:', f)
"
```

Expected output: `OK: <PIL.ImageFont.FreeTypeFont object ...>`

- [ ] **Step 4: Commit**

```bash
git add flint/assets/fonts/fa-solid-900.ttf flint/assets/fonts/README.md
git commit -m "feat(assets): add Font Awesome 6 Free Solid TTF (OFL-1.1)"
```

---

### Task 2: Add `load_icon_font` to `flint/display/theme.py`

**Files:**
- Modify: `flint/display/theme.py`
- Test: `tests/test_theme.py`

- [ ] **Step 1: Write failing tests**

Add to `tests/test_theme.py`:

```python
from flint.display.theme import load_icon_font


def test_load_icon_font_returns_font_object():
    from PIL import ImageFont
    font = load_icon_font(32)
    assert font is not None
    assert isinstance(font, (ImageFont.ImageFont, ImageFont.FreeTypeFont))


def test_load_icon_font_different_sizes_return_distinct_fonts():
    f1 = load_icon_font(16)
    f2 = load_icon_font(80)
    # Different sizes — at minimum different objects
    assert f1 is not f2


def test_load_icon_font_uses_fa_solid_when_present(tmp_path, monkeypatch):
    """load_icon_font picks up fa-solid-900.ttf from assets/fonts/ dir."""
    import shutil, os
    import flint.display.theme as theme_mod

    # Copy the real TTF to a temp dir and patch the module's search path
    real_ttf = os.path.join(
        os.path.dirname(theme_mod.__file__), "..", "assets", "fonts", "fa-solid-900.ttf"
    )
    real_ttf = os.path.normpath(real_ttf)
    dest = tmp_path / "fa-solid-900.ttf"
    shutil.copy(real_ttf, dest)

    monkeypatch.setattr(theme_mod, "_ICON_TTF_PATH", str(dest))
    from PIL import ImageFont
    font = theme_mod.load_icon_font(32)
    assert isinstance(font, ImageFont.FreeTypeFont)
```

- [ ] **Step 2: Run to confirm failure**

```bash
pytest tests/test_theme.py::test_load_icon_font_returns_font_object -v
```

Expected: `ImportError: cannot import name 'load_icon_font'`

- [ ] **Step 3: Implement `_ICON_TTF_PATH` and `load_icon_font` in `flint/display/theme.py`**

Add after the existing `_TTF_PATH` line (line 83) and `_SYSTEM_FONTS` block, before `load_font`:

```python
def _find_icon_ttf() -> str | None:
    """Find FA-style icon TTF in assets/fonts/. Prefers fa-*.ttf, then *icon*.ttf."""
    try:
        entries = sorted(os.listdir(_ASSETS_FONT_DIR))
    except OSError:
        return None
    for name in entries:
        low = name.lower()
        if low.startswith("fa-") and low.endswith(".ttf"):
            return os.path.join(_ASSETS_FONT_DIR, name)
    for name in entries:
        low = name.lower()
        if "icon" in low and low.endswith(".ttf"):
            return os.path.join(_ASSETS_FONT_DIR, name)
    return None


_ICON_TTF_PATH: str | None = _find_icon_ttf()


def load_icon_font(px: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the icon font at *px* size.

    Uses fa-solid-900.ttf (or any fa-*.ttf / *icon*.ttf) from assets/fonts/.
    Falls back to the text font so rendering never crashes.
    """
    if _ICON_TTF_PATH:
        try:
            return ImageFont.truetype(_ICON_TTF_PATH, px)
        except Exception:
            pass
    return _load_font_px(px)
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_theme.py -v
```

Expected: all theme tests pass, including the three new ones.

- [ ] **Step 5: Commit**

```bash
git add flint/display/theme.py tests/test_theme.py
git commit -m "feat(theme): add load_icon_font with FA TTF auto-discovery"
```

---

### Task 3: Add `font_icon_ttf` field to `flint/ui/theme.py`

**Files:**
- Modify: `flint/ui/theme.py`
- Test: `tests/test_theme.py`

- [ ] **Step 1: Write failing test**

Add to `tests/test_theme.py`:

```python
def test_theme_font_icon_ttf_defaults_to_none():
    t = Theme()
    assert t.font_icon_ttf is None


def test_theme_font_icon_ttf_can_be_set():
    t = Theme(font_icon_ttf="/some/path/font.ttf")
    assert t.font_icon_ttf == "/some/path/font.ttf"
```

- [ ] **Step 2: Run to confirm failure**

```bash
pytest tests/test_theme.py::test_theme_font_icon_ttf_defaults_to_none -v
```

Expected: `FAIL` — `Theme` has no `font_icon_ttf` attribute.

- [ ] **Step 3: Add field to `flint/ui/theme.py`**

In `flint/ui/theme.py`, add after `font_size_icon`:

```python
    font_icon_ttf: str | None = None  # override icon font path; None = auto-discover
```

Full updated `Theme` dataclass body:

```python
@dataclass
class Theme:
    # Colors
    bg: tuple[int, int, int]         = BG_PRIMARY
    fg: tuple[int, int, int]         = TEXT_PRIMARY
    accent: tuple[int, int, int]     = CYAN_500
    muted: tuple[int, int, int]      = TEXT_MUTED
    status_bg: tuple[int, int, int]  = STONE_900

    # Typography (px sizes for PIL ImageFont)
    font_size_xs: int   = TEXT_SIZE["xs"]
    font_size_sm: int   = TEXT_SIZE["sm"]
    font_size_md: int   = TEXT_SIZE["base"]
    font_size_lg: int   = TEXT_SIZE["lg"]
    font_size_icon: int = TEXT_SIZE["7xl"]
    font_icon_ttf: str | None = None  # override icon font path; None = auto-discover

    # Spacing
    status_bar_h: int     = SPACE[4] + 2  # ~18px
    module_label_h: int   = SPACE[4] + 2  # ~18px
    padding_x: int        = SPACE[2]      # 8px
    padding_y: int        = SPACE[1]      # 4px
    carousel_arrow_w: int = SPACE[3]      # 12px
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_theme.py -v
```

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add flint/ui/theme.py tests/test_theme.py
git commit -m "feat(ui): add font_icon_ttf field to Theme"
```

---

### Task 4: Update `flint/ui/carousel.py` to use `load_icon_font`

**Files:**
- Modify: `flint/ui/carousel.py`
- Test: `tests/test_carousel.py`

- [ ] **Step 1: Check existing carousel tests**

```bash
cat tests/test_carousel.py
```

Note what's already tested — you only need to add a test that the icon renders without crashing when the FA font is present.

- [ ] **Step 2: Write failing test**

Add to `tests/test_carousel.py`:

```python
def test_carousel_renders_fa_icon_without_crash():
    """Icon that is a FA codepoint string renders without raising."""
    from flint.ui.carousel import CarouselItem, CarouselScreen
    from flint.ui.theme import Theme
    from flint.display.config import ScaledDraw
    from PIL import Image

    items = [CarouselItem(label="WiFi", icon="")]  # FA wifi glyph
    screen = CarouselScreen(items=items, on_select=lambda i: None, module_name="Test")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    theme = Theme()
    screen.render(draw, img, theme)  # must not raise
```

- [ ] **Step 3: Run to confirm it already passes or identify failure mode**

```bash
pytest tests/test_carousel.py::test_carousel_renders_fa_icon_without_crash -v
```

If it passes already (glyph renders as □ with text font): that's fine — the test still validates the render path. If it raises: that's the failure to fix.

- [ ] **Step 4: Update `flint/ui/carousel.py` to use `load_icon_font`**

Change the import at the top of `flint/ui/carousel.py`. Replace:

```python
from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT, ScaledDraw, _default_font
```

With:

```python
from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT, ScaledDraw, _default_font
from flint.display.theme import load_icon_font as _load_icon_font
```

Then in `CarouselScreen.render`, replace:

```python
        font_icon = _default_font(icon_size)
```

With:

```python
        font_icon = _load_icon_font(icon_size)
```

- [ ] **Step 5: Run all tests**

```bash
pytest tests/test_carousel.py tests/test_shell.py -v
```

Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add flint/ui/carousel.py tests/test_carousel.py
git commit -m "feat(carousel): use load_icon_font for icon glyph rendering"
```

---

### Task 5: Create `flint/shell/categories.py`

**Files:**
- Create: `flint/shell/categories.py`
- Test: `tests/test_shell.py`

- [ ] **Step 1: Write failing test**

Add to `tests/test_shell.py`:

```python
def test_category_icons_module_exports_dict():
    from flint.shell.categories import CATEGORY_ICONS
    assert isinstance(CATEGORY_ICONS, dict)
    assert len(CATEGORY_ICONS) > 0


def test_category_icons_known_categories_present():
    from flint.shell.categories import CATEGORY_ICONS
    for cat in ("WiFi", "Bluetooth", "Network", "System"):
        assert cat in CATEGORY_ICONS, f"Missing category icon: {cat}"
        assert isinstance(CATEGORY_ICONS[cat], str)
        assert len(CATEGORY_ICONS[cat]) == 1, f"Icon for {cat} should be a single char"
```

- [ ] **Step 2: Run to confirm failure**

```bash
pytest tests/test_shell.py::test_category_icons_module_exports_dict -v
```

Expected: `ModuleNotFoundError: No module named 'flint.shell.categories'`

- [ ] **Step 3: Create `flint/shell/categories.py`**

```python
"""Category fallback icons using Font Awesome 6 Free Solid codepoints."""

CATEGORY_ICONS: dict[str, str] = {
    "WiFi":      "",  # fa-wifi
    "Bluetooth": "",  # fa-bluetooth
    "IR":        "",  # fa-eye (no dedicated IR glyph in FA Free)
    "NFC":       "",  # fa-sitemap
    "System":    "",  # fa-gear
    "Network":   "",  # fa-network-wired
    "Recon":     "",  # fa-magnifying-glass
    "BLE":       "",  # fa-bluetooth
    "RF":        "",  # fa-tower-broadcast
    "Files":     "",  # fa-folder
    "Utils":     "",  # fa-screwdriver-wrench
    "Dummy":     "",  # fa-flask
}
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_shell.py -v
```

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add flint/shell/categories.py tests/test_shell.py
git commit -m "feat(shell): add categories.py with FA6 icon codepoints"
```

---

### Task 6: Clean up `flint/shell/shell.py`

**Files:**
- Modify: `flint/shell/shell.py`

- [ ] **Step 1: Replace the two dicts and helper functions**

Open `flint/shell/shell.py`. Remove the `_CATEGORY_ICONS` dict, `_TOOL_ICONS` dict, and replace `_category_icon` and `_tool_icon` with:

```python
from flint.shell.categories import CATEGORY_ICONS


def _category_icon(cat: str) -> str | None:
    return CATEGORY_ICONS.get(cat)


def _tool_icon(tool_id: str, tool_icon: str | None, cat: str) -> str | None:
    if tool_icon:
        return tool_icon
    return CATEGORY_ICONS.get(cat)
```

The complete updated top of `shell.py` (lines 1–49 replaced):

```python
from __future__ import annotations
from typing import TYPE_CHECKING

from flint.display.theme import THEME as _DEFAULT_THEME
from flint.shell.categories import CATEGORY_ICONS
from flint.ui.app_shell import AppShell
from flint.ui.carousel import CarouselItem, CarouselScreen
from flint.ui.nav_stack import NavStack
from flint.ui.theme import Theme
from flint.ui.tool_screen import ToolScreen

if TYPE_CHECKING:
    from flint.core.context import FlintContext
    from flint.core.registry import Registry
    from PIL import Image


def _category_icon(cat: str) -> str | None:
    return CATEGORY_ICONS.get(cat)


def _tool_icon(tool_id: str, tool_icon: str | None, cat: str) -> str | None:
    if tool_icon:
        return tool_icon
    return CATEGORY_ICONS.get(cat)
```

- [ ] **Step 2: Run tests**

```bash
pytest tests/test_shell.py -v
```

Expected: all pass.

- [ ] **Step 3: Run lint**

```bash
make lint
```

Expected: no errors.

- [ ] **Step 4: Commit**

```bash
git add flint/shell/shell.py
git commit -m "refactor(shell): remove inline icon dicts, delegate to categories.py"
```

---

### Task 7: Add `icon` to WiFi tools

**Files:**
- Modify: `tools/wifi/wifi_scan.py`, `tools/wifi/wifi_deauth.py`, `tools/wifi/aireplay_ng.py`, `tools/wifi/airmon_ng.py`, `tools/wifi/airodump_ng.py`, `tools/wifi/bettercap.py`, `tools/wifi/iw.py`, `tools/wifi/kismet.py`, `tools/wifi/nmcli.py`, `tools/wifi/wavemon.py`

For each file, find the `icon = None` line (or the `category = "WiFi"` line if `icon` is absent) and set:

| Tool file | icon value | FA name |
|-----------|-----------|---------|
| `wifi_scan.py` | `""` | fa-wifi |
| `wifi_deauth.py` | `""` | fa-bolt |
| `aireplay_ng.py` | `""` | fa-bolt |
| `airmon_ng.py` | `""` | fa-wifi |
| `airodump_ng.py` | `""` | fa-wifi |
| `bettercap.py` | `""` | fa-bolt |
| `iw.py` | `""` | fa-wifi |
| `kismet.py` | `""` | fa-wifi |
| `nmcli.py` | `""` | fa-wifi |
| `wavemon.py` | `""` | fa-wifi |

- [ ] **Step 1: Edit each WiFi tool**

For tools that already have `icon = None`, replace:
```python
    icon = None
```
With the appropriate value from the table above (e.g., for `wifi_scan.py`):
```python
    icon = ""  # fa-wifi
```

For tools that do not have an `icon` line, add it after `category = "WiFi"`:
```python
    category = "WiFi"
    icon = ""  # fa-wifi
```

- [ ] **Step 2: Run registry validation**

```bash
pytest tests/test_registry.py -v
```

Expected: all pass.

- [ ] **Step 3: Commit**

```bash
git add tools/wifi/
git commit -m "feat(wifi): add FA6 icon codepoints to all WiFi tools"
```

---

### Task 8: Add `icon` to Network tools

**Files:**
- Modify: all `tools/net/*.py` tool files (not `ping_parser.py`, not `__init__.py`)

| Tool file | icon value | FA name |
|-----------|-----------|---------|
| `ping.py` | `""` | fa-route |
| `fping.py` | `""` | fa-route |
| `traceroute.py` | `""` | fa-route |
| `tracepath.py` | `""` | fa-route |
| `mtr.py` | `""` | fa-route |
| `nmap.py` | `""` | fa-crosshairs |
| `masscan.py` | `""` | fa-crosshairs |
| `arp_scan.py` | `""` | fa-crosshairs |
| `nbtscan.py` | `""` | fa-crosshairs |
| `curl.py` | `""` | fa-globe |
| `wget.py` | `""` | fa-globe |
| `whois.py` | `""` | fa-globe |
| `dig.py` | `""` | fa-globe |
| `nslookup.py` | `""` | fa-globe |
| `nc.py` | `""` | fa-terminal |
| `socat.py` | `""` | fa-terminal |
| `avahi_browse.py` | `""` | fa-database |

- [ ] **Step 1: Add `icon` to each network tool**

For each tool, add after `category = "Network"` (or replace existing `icon = None`):
```python
    icon = "<codepoint>"  # fa-<name>
```

Example for `ping.py` — find `id = "ping"` and add:
```python
    icon = ""  # fa-route
```

Example for `nmap.py` — add after `id = "nmap"`:
```python
    icon = ""  # fa-crosshairs
```

- [ ] **Step 2: Run registry validation**

```bash
pytest tests/test_registry.py -v
```

Expected: all pass.

- [ ] **Step 3: Commit**

```bash
git add tools/net/
git commit -m "feat(net): add FA6 icon codepoints to all Network tools"
```

---

### Task 9: Add `icon` to BLE/Bluetooth tools and remaining tools

**Files:**
- Modify: `tools/ble/bleah.py`, `tools/ble/bluetoothctl.py`, `tools/ble/btmon.py`, `tools/ble/gatttool.py`, `tools/ble/ubertooth.py`, `tools/dummy/dummy.py`, `tools/system/web_server_tool.py`

| Tool file | icon value | FA name |
|-----------|-----------|---------|
| `bleah.py` | `""` | fa-bluetooth |
| `bluetoothctl.py` | `""` | fa-bluetooth |
| `btmon.py` | `""` | fa-bluetooth |
| `gatttool.py` | `""` | fa-bluetooth |
| `ubertooth.py` | `""` | fa-bluetooth |
| `dummy.py` | `""` | fa-flask |
| `web_server_tool.py` | `""` | fa-terminal |

- [ ] **Step 1: Edit each file**

For each, replace `icon = None` with the appropriate value, or add after `category`:

```python
    icon = ""  # fa-bluetooth    (BLE tools)
    icon = ""  # fa-flask        (dummy.py)
    icon = ""  # fa-terminal     (web_server_tool.py)
```

- [ ] **Step 2: Run registry validation**

```bash
pytest tests/test_registry.py -v
```

Expected: all pass.

- [ ] **Step 3: Commit**

```bash
git add tools/ble/ tools/dummy/ tools/system/
git commit -m "feat(ble,system): add FA6 icon codepoints to BLE and System tools"
```

---

### Task 10: Full verification

- [ ] **Step 1: Run the full test suite**

```bash
make test
```

Expected: all tests pass, no failures.

- [ ] **Step 2: Run lint**

```bash
make lint
```

Expected: no ruff or mypy errors.

- [ ] **Step 3: Run the emulator and verify icons visually**

```bash
make run
```

Navigate with LEFT/RIGHT arrows. Verify:
- Category icons show as FA glyphs (not Unicode symbols or □ boxes).
- Labels (text) are readable and use the normal font.
- No crashes when navigating into any category or tool.

- [ ] **Step 4: Final commit if any minor fixes were needed**

```bash
git add -p
git commit -m "fix(icons): address visual issues found in emulator run"
```

---

## Icon Codepoint Reference

| Codepoint | FA name | Used for |
|-----------|---------|---------|
| `` | fa-wifi | WiFi category + most WiFi tools |
| `` | fa-bolt | Deauth/attack WiFi tools |
| `` | fa-bluetooth | Bluetooth/BLE |
| `` | fa-eye | IR |
| `` | fa-sitemap | NFC |
| `` | fa-gear | System |
| `` | fa-network-wired | Network category |
| `` | fa-magnifying-glass | Recon |
| `` | fa-tower-broadcast | RF |
| `` | fa-folder | Files |
| `` | fa-screwdriver-wrench | Utils |
| `` | fa-flask | Dummy |
| `` | fa-route | Ping/traceroute tools |
| `` | fa-crosshairs | Scanner tools (nmap, masscan) |
| `` | fa-globe | Web/DNS tools |
| `` | fa-terminal | Terminal tools (nc, socat, web_server) |
| `` | fa-database | Service discovery (avahi) |
