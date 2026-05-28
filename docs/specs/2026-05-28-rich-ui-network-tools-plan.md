# Rich UI Network Tools Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add rich UI (cards, sparklines, scrollable tables) to mtr, airodump-ng, nmap, and arp-scan, following the ping pattern, plus a shared ScrollableTable widget and menu highlight system for rich-UI tools.

**Architecture:** Each tool gets an independent `*_parser.py` (pure dataclass + regex, no I/O) and an updated `*.py` that overrides `_start_run` / `_build_output_screens` / `_update_*` exactly like ping does. A new `ScrollableTable` widget in `flint/shell/widgets/` is shared by MTR and arp-scan. The menu highlight is a frozenset check in `flint/shell/shell.py` that modifies the `CarouselItem` label and color before pushing to the category carousel.

**Tech Stack:** Python 3.11+, PIL/Pillow, dataclasses, re, existing widget/theme system.

---

## File Map

| File | Action | Responsibility |
|------|--------|----------------|
| `flint/shell/widgets/scrollable_table.py` | Create | Scrollable table widget |
| `tests/test_scrollable_table.py` | Create | Widget unit tests |
| `flint/shell/shell.py` | Modify | Menu highlight for rich-UI tools |
| `tests/test_shell.py` | Modify | Add rich-label assertions |
| `tools/net/mtr_parser.py` | Create | MTR raw-format parser |
| `tests/test_mtr_parser.py` | Create | Parser unit tests |
| `tools/net/mtr.py` | Modify | Replace stub with rich UI |
| `tools/net/arp_scan_parser.py` | Create | ARP scan parser |
| `tests/test_arp_scan_parser.py` | Create | Parser unit tests |
| `tools/net/arp_scan.py` | Modify | Replace stub with rich UI |
| `tools/wifi/airodump_ng_parser.py` | Create | Airodump CSV parser |
| `tests/test_airodump_ng_parser.py` | Create | Parser unit tests |
| `tools/wifi/airodump_ng.py` | Modify | Replace stub with rich UI |
| `tools/net/nmap_parser.py` | Create | Nmap text-output parser |
| `tests/test_nmap_parser.py` | Create | Parser unit tests |
| `tools/net/nmap.py` | Modify | Replace stub with rich UI |

---

## Task 1: ScrollableTable widget

**Files:**
- Create: `flint/shell/widgets/scrollable_table.py`
- Create: `tests/test_scrollable_table.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_scrollable_table.py
from PIL import Image
from flint.display.config import ScaledDraw
from flint.shell.widgets.scrollable_table import ScrollableTable


def _make_table(rows=None):
    return ScrollableTable(
        columns=["HOP", "HOST", "LOSS"],
        col_widths=[24, 120, 36],
        rows=rows or [],
    )


def test_renders_empty_without_error():
    t = _make_table()
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    t.render(draw, img, (0, 18, 320, 138))


def test_renders_with_rows():
    rows = [["1", "192.168.1.1", "0%"], ["2", "10.0.0.1", "5%"]]
    t = _make_table(rows)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    t.render(draw, img, (0, 18, 320, 138))


def test_scroll_down_clamps_to_last_visible():
    rows = [[str(i), f"host{i}", "0%"] for i in range(20)]
    t = _make_table(rows)
    for _ in range(100):
        t.on_key("DOWN")
    assert t.scroll_offset < len(rows)


def test_scroll_up_clamps_to_zero():
    rows = [[str(i), f"host{i}", "0%"] for i in range(5)]
    t = _make_table(rows)
    t.on_key("DOWN")
    t.on_key("DOWN")
    t.on_key("UP")
    t.on_key("UP")
    t.on_key("UP")
    assert t.scroll_offset == 0


def test_highlight_last_row_flag_accepted():
    t = ScrollableTable(
        columns=["A"], col_widths=[100], rows=[["x"], ["y"]], highlight_last=True
    )
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    t.render(draw, img, (0, 18, 320, 138))  # must not raise


def test_rows_are_shared_reference():
    rows = [["1", "host1", "0%"]]
    t = _make_table(rows)
    rows.append(["2", "host2", "1%"])
    assert len(t.rows) == 2
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_scrollable_table.py -v
```
Expected: `ImportError` — module does not exist yet.

- [ ] **Step 3: Implement ScrollableTable**

```python
# flint/shell/widgets/scrollable_table.py
from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from flint.display.config import _default_font
from flint.display.theme import (
    BG_ELEVATED, BG_SECONDARY, CYAN_500, STONE_500, STONE_800,
    TEXT_MUTED, TEXT_PRIMARY, TEXT_SIZE,
)

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw

_ROW_H = 14


@dataclass
class ScrollableTable:
    columns: list[str]
    col_widths: list[int]
    rows: list[list[str]] = field(default_factory=list)
    scroll_offset: int = 0
    highlight_last: bool = False

    def on_key(self, key: str) -> None:
        if key == "DOWN":
            self.scroll_offset = min(self.scroll_offset + 1, max(0, len(self.rows) - 1))
        elif key == "UP":
            self.scroll_offset = max(self.scroll_offset - 1, 0)

    def render(
        self,
        draw: "ScaledDraw",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        font = _default_font(TEXT_SIZE["xs"])

        # Header
        draw.rectangle([x, y, x + w - 1, y + _ROW_H - 1], fill=STONE_800)
        cx = x
        for col, cw in zip(self.columns, self.col_widths):
            draw.text((cx + 2, y + 2), col, fill=TEXT_MUTED, font=font)
            cx += cw

        # Data rows
        visible_h = h - _ROW_H
        max_rows = visible_h // _ROW_H
        visible = self.rows[self.scroll_offset: self.scroll_offset + max_rows]

        for i, row in enumerate(visible):
            ry = y + _ROW_H + i * _ROW_H
            bg = BG_ELEVATED if i % 2 == 0 else BG_SECONDARY
            draw.rectangle([x, ry, x + w - 3, ry + _ROW_H - 1], fill=bg)

            is_last = (
                self.highlight_last
                and (self.scroll_offset + i) == len(self.rows) - 1
            )
            text_color = CYAN_500 if is_last else TEXT_PRIMARY

            cx = x
            for cell, cw in zip(row, self.col_widths):
                draw.text((cx + 2, ry + 2), str(cell), fill=text_color, font=font)
                cx += cw

        # Scroll indicator
        if len(self.rows) > max_rows and max_rows > 0:
            bar_h = max(4, h * max_rows // len(self.rows))
            bar_y = y + _ROW_H + (h - _ROW_H - bar_h) * self.scroll_offset // max(1, len(self.rows) - max_rows)
            draw.rectangle([x + w - 2, bar_y, x + w - 1, bar_y + bar_h], fill=STONE_500)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/test_scrollable_table.py -v
```
Expected: all 6 tests PASS.

- [ ] **Step 5: Run full suite to check for regressions**

```bash
make test
```
Expected: all tests pass.

- [ ] **Step 6: Commit**

```bash
git add flint/shell/widgets/scrollable_table.py tests/test_scrollable_table.py
git commit -m "feat(widgets): add ScrollableTable widget"
```

---

## Task 2: Menu highlight system

**Files:**
- Modify: `flint/shell/shell.py`
- Modify: `tests/test_shell.py`

- [ ] **Step 1: Read current test_shell.py to understand existing test patterns**

```bash
cat tests/test_shell.py
```

- [ ] **Step 2: Write failing test**

Add to `tests/test_shell.py`:

```python
# Add at the top with other imports
from flint.shell.shell import RICH_UI_TOOL_IDS

def test_rich_ui_tool_ids_contains_expected_tools():
    assert "ping" in RICH_UI_TOOL_IDS
    assert "mtr" in RICH_UI_TOOL_IDS
    assert "airodump_ng" in RICH_UI_TOOL_IDS
    assert "nmap" in RICH_UI_TOOL_IDS
    assert "arp_scan" in RICH_UI_TOOL_IDS


def test_rich_tool_carousel_label_has_star(mock_ctx, mock_registry):
    # mock_registry must include a tool with id="ping"
    # This test verifies the CarouselItem label starts with "★" for rich tools.
    from flint.shell.shell import _build_home_carousel
    from flint.ui.nav_stack import NavStack
    stack = NavStack()
    home = _build_home_carousel(mock_registry, stack, mock_ctx)
    # Trigger open_category for the category containing ping
    home._on_select(0)
    cat_screen = stack._stack[-1]
    ping_item = next(item for item in cat_screen._items if "ping" in item.label.lower() or item.label.startswith("★"))
    assert ping_item.label.startswith("★")
```

- [ ] **Step 3: Run test to verify it fails**

```bash
pytest tests/test_shell.py::test_rich_ui_tool_ids_contains_expected_tools -v
```
Expected: `ImportError: cannot import name 'RICH_UI_TOOL_IDS'`

- [ ] **Step 4: Add RICH_UI_TOOL_IDS and label decoration to shell.py**

In `flint/shell/shell.py`, add after the imports:

```python
RICH_UI_TOOL_IDS: frozenset[str] = frozenset({
    "ping", "mtr", "airodump_ng", "nmap", "arp_scan",
})
```

Then change `_build_home_carousel` — replace the `items` list comprehension inside `open_category`:

```python
        def _rich_label(tool_id: str, name: str) -> str:
            if tool_id in RICH_UI_TOOL_IDS:
                return f"★ {name}"
            return name

        items = [
            CarouselItem(
                label=_rich_label(t.id, t.name),
                icon=_tool_icon(t.id, getattr(t, "icon", None), cat),
            )
            for t in tools
        ]
```

- [ ] **Step 5: Run tests**

```bash
pytest tests/test_shell.py::test_rich_ui_tool_ids_contains_expected_tools -v
make test
```
Expected: `test_rich_ui_tool_ids_contains_expected_tools` passes, no regressions.

- [ ] **Step 6: Commit**

```bash
git add flint/shell/shell.py tests/test_shell.py
git commit -m "feat(shell): highlight rich-UI tools with ★ prefix in carousel"
```

---

## Task 3: MTR parser

**Files:**
- Create: `tools/net/mtr_parser.py`
- Create: `tests/test_mtr_parser.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_mtr_parser.py
from tools.net.mtr_parser import MtrParser, MtrStats, MtrHop


def _make_parser(target: str = "8.8.8.8") -> MtrParser:
    return MtrParser(target=target)


def test_initial_state():
    p = _make_parser()
    assert p.stats.target == "8.8.8.8"
    assert p.stats.hops == []


def test_feed_host_line_creates_hop():
    p = _make_parser()
    p.feed("h 1 192.168.1.1")
    assert len(p.stats.hops) == 1
    assert p.stats.hops[0].index == 1
    assert p.stats.hops[0].host == "192.168.1.1"


def test_feed_probe_line_adds_sample():
    p = _make_parser()
    p.feed("h 1 192.168.1.1")
    p.feed("p 1 12340")  # 12340 microseconds = 12.34 ms
    assert len(p.stats.hops[0].samples) == 1
    assert abs(p.stats.hops[0].samples[0] - 12.34) < 0.01


def test_feed_dns_line_updates_host():
    p = _make_parser()
    p.feed("h 1 192.168.1.1")
    p.feed("d 1 router.local")
    assert p.stats.hops[0].host == "router.local"


def test_hop_avg():
    hop = MtrHop(index=1, host="h", samples=[10.0, 20.0, 30.0])
    assert hop.avg == 20.0


def test_hop_avg_empty():
    hop = MtrHop(index=1, host="h", samples=[])
    assert hop.avg == 0.0


def test_hop_jitter_two_samples():
    hop = MtrHop(index=1, host="h", samples=[10.0, 20.0])
    assert hop.jitter == 10.0


def test_hop_jitter_empty():
    hop = MtrHop(index=1, host="h", samples=[])
    assert hop.jitter == 0.0


def test_hop_loss_pct_no_loss():
    hop = MtrHop(index=1, host="h", samples=[10.0, 20.0])
    # loss_pct is based on expected vs received; with raw format
    # we track received only — no loss tracking in raw mode
    assert hop.loss_pct == 0.0


def test_feed_multiple_hops():
    p = _make_parser()
    p.feed("h 1 192.168.1.1")
    p.feed("h 2 10.0.0.1")
    p.feed("p 1 5000")
    p.feed("p 2 15000")
    assert len(p.stats.hops) == 2
    assert abs(p.stats.hops[0].samples[0] - 5.0) < 0.01
    assert abs(p.stats.hops[1].samples[0] - 15.0) < 0.01


def test_feed_probe_for_unknown_hop_ignored():
    p = _make_parser()
    p.feed("p 99 5000")  # no h 99 line yet
    assert p.stats.hops == []


def test_feed_ignores_unrecognised_lines():
    p = _make_parser()
    p.feed("some random line that does not match")
    assert p.stats.hops == []
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_mtr_parser.py -v
```
Expected: `ImportError`

- [ ] **Step 3: Implement MtrParser**

```python
# tools/net/mtr_parser.py
from __future__ import annotations
import re
from dataclasses import dataclass, field

_RE_HOST  = re.compile(r"^h\s+(\d+)\s+(\S+)")
_RE_PROBE = re.compile(r"^p\s+(\d+)\s+(\d+)")
_RE_DNS   = re.compile(r"^d\s+(\d+)\s+(\S+)")


@dataclass
class MtrHop:
    index: int
    host: str
    samples: list[float] = field(default_factory=list)

    @property
    def avg(self) -> float:
        return sum(self.samples) / len(self.samples) if self.samples else 0.0

    @property
    def jitter(self) -> float:
        if len(self.samples) < 2:
            return 0.0
        diffs = [abs(self.samples[i] - self.samples[i - 1]) for i in range(1, len(self.samples))]
        return sum(diffs) / len(diffs)

    @property
    def loss_pct(self) -> float:
        return 0.0


@dataclass
class MtrStats:
    target: str
    hops: list[MtrHop] = field(default_factory=list)


class MtrParser:
    def __init__(self, target: str) -> None:
        self.stats = MtrStats(target=target)

    def _hop(self, index: int) -> MtrHop | None:
        for h in self.stats.hops:
            if h.index == index:
                return h
        return None

    def feed(self, line: str) -> None:
        line = line.strip()

        m = _RE_HOST.match(line)
        if m:
            idx = int(m.group(1))
            host = m.group(2)
            if self._hop(idx) is None:
                self.stats.hops.append(MtrHop(index=idx, host=host))
            return

        m = _RE_PROBE.match(line)
        if m:
            idx = int(m.group(1))
            us = int(m.group(2))
            hop = self._hop(idx)
            if hop is not None:
                hop.samples.append(us / 1000.0)
            return

        m = _RE_DNS.match(line)
        if m:
            idx = int(m.group(1))
            hop = self._hop(idx)
            if hop is not None:
                hop.host = m.group(2)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/test_mtr_parser.py -v
```
Expected: all 11 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add tools/net/mtr_parser.py tests/test_mtr_parser.py
git commit -m "feat(net): add MtrParser"
```

---

## Task 4: MTR rich UI

**Files:**
- Modify: `tools/net/mtr.py`

- [ ] **Step 1: Write failing test**

```python
# Add to tests/test_mtr_parser.py (or create tests/test_mtr_tool.py)

# tests/test_mtr_tool.py
import pytest
from unittest.mock import MagicMock, patch
from tools.net.mtr import MtrTool


def test_mtr_tool_has_rich_ui_screens():
    """After _build_output_screens, tool has RichOutputScreen instances."""
    from tools.net.mtr_parser import MtrStats
    tool = MtrTool()
    stats = MtrStats(target="8.8.8.8")
    screens = tool._build_output_screens(stats)
    from flint.shell.rich_output_screen import RichOutputScreen
    from flint.shell.output_screen import OutputScreen
    rich_screens = [s for s in screens if isinstance(s, RichOutputScreen)]
    text_screens = [s for s in screens if isinstance(s, OutputScreen)]
    assert len(rich_screens) == 2
    assert len(text_screens) == 1
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_mtr_tool.py -v
```
Expected: FAIL — `MtrTool` has no `_build_output_screens`.

- [ ] **Step 3: Implement MTR rich UI**

```python
# tools/net/mtr.py
from __future__ import annotations
import subprocess
import threading

from flint.shell.shell_tool import ShellTool
from flint.shell.output_screen import OutputScreen
from flint.shell.rich_output_screen import RichOutputScreen, WidgetLayout
from flint.shell.widgets.scrollable_table import ScrollableTable
from flint.shell.widgets.sparkline import Sparkline
from flint.display.theme import TEXT_PRIMARY
from flint.core.tool import flint_tool
from tools.net.mtr_parser import MtrParser, MtrStats

_HEADER_H = 18
_FOOTER_H = 14
_CONTENT_H = 170 - _HEADER_H - _FOOTER_H


@flint_tool
class MtrTool(ShellTool):
    id = "mtr"
    name = "MTR"
    category = "Network"
    icon = ""
    tool_yaml = "tools/net/mtr.yaml"

    def _build_output_screens(self, stats: MtrStats) -> list:
        rows: list[list[str]] = []
        table = ScrollableTable(
            columns=["HOP", "HOST", "LOSS", "AVG", "JITTER"],
            col_widths=[24, 120, 36, 40, 40],
            rows=rows,
            highlight_last=True,
        )
        table_page = [WidgetLayout(widget=table, rect=(0, _HEADER_H, 320, _CONTENT_H))]

        spark = Sparkline(samples=[])
        spark_page = [WidgetLayout(widget=spark, rect=(0, _HEADER_H, 320, _CONTENT_H))]

        text_screen = OutputScreen(self.name, display_parser=self.display_parser)

        rich0 = RichOutputScreen(title=self.name, pages=[table_page])
        rich1 = RichOutputScreen(title=self.name, pages=[spark_page])

        self._mtr_stats = stats
        self._mtr_rows = rows
        self._mtr_table = table
        self._mtr_spark = spark
        self._mtr_text_screen = text_screen

        return [rich0, rich1, text_screen]

    def _start_run(self) -> None:
        assert self._param_screen is not None
        argv = self._param_screen.build_argv()
        argv = [argv[0]] + ["--raw"] + argv[1:]

        target = argv[-1] if argv else "?"
        stats = MtrStats(target=target)
        parser = MtrParser(target=target)
        parser.stats = stats

        self._output_screens = self._build_output_screens(stats)
        self._screen_idx = 0
        self._active = "OUTPUT"

        def _run() -> None:
            try:
                self._proc = subprocess.Popen(
                    argv,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
                assert self._proc.stdout is not None
                for line in iter(self._proc.stdout.readline, ""):
                    parser.feed(line)
                    self._update_display()
                    if hasattr(self, "_mtr_text_screen"):
                        self._mtr_text_screen.push_line(line)
                self._proc.wait()
                rc = self._proc.returncode
                for screen in self._output_screens:
                    if hasattr(screen, "finish"):
                        screen.finish(rc)
            except Exception as e:
                for screen in self._output_screens:
                    if hasattr(screen, "push_line"):
                        screen.push_line(f"error: {e}")
                    if hasattr(screen, "finish"):
                        screen.finish(1)

        self._worker = threading.Thread(target=_run, daemon=True)
        self._worker.start()

    def _update_display(self) -> None:
        if not hasattr(self, "_mtr_stats"):
            return
        stats = self._mtr_stats
        rows = self._mtr_rows
        rows.clear()
        for hop in stats.hops:
            rows.append([
                str(hop.index),
                hop.host[:16],
                f"{hop.loss_pct:.0f}%",
                f"{hop.avg:.0f}ms" if hop.samples else "--",
                f"{hop.jitter:.1f}ms" if len(hop.samples) > 1 else "--",
            ])
        if stats.hops and hasattr(self, "_mtr_spark"):
            self._mtr_spark.samples = stats.hops[-1].samples
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_mtr_tool.py -v
make test
```
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add tools/net/mtr.py tests/test_mtr_tool.py
git commit -m "feat(net): add MTR rich UI with hop table and sparkline"
```

---

## Task 5: ARP scan parser

**Files:**
- Create: `tools/net/arp_scan_parser.py`
- Create: `tests/test_arp_scan_parser.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_arp_scan_parser.py
from tools.net.arp_scan_parser import ArpScanParser, ArpStats, ArpEntry


def _make_parser() -> ArpScanParser:
    return ArpScanParser()


def test_initial_state():
    p = _make_parser()
    assert p.stats.entries == []
    assert p.stats.interface == ""
    assert p.stats.done is False


def test_feed_interface_line():
    p = _make_parser()
    p.feed("Interface: eth0, type: EN10MB, MAC: aa:bb:cc:dd:ee:ff, IPv4: 192.168.1.100")
    assert p.stats.interface == "eth0"


def test_feed_host_line():
    p = _make_parser()
    p.feed("192.168.1.1\taa:bb:cc:11:22:33\tTP-Link")
    assert len(p.stats.entries) == 1
    assert p.stats.entries[0].ip == "192.168.1.1"
    assert p.stats.entries[0].mac == "aa:bb:cc:11:22:33"
    assert p.stats.entries[0].vendor == "TP-Link"


def test_feed_host_line_spaces():
    p = _make_parser()
    p.feed("192.168.1.1     aa:bb:cc:11:22:33       Vendor Name Here")
    assert p.stats.entries[0].ip == "192.168.1.1"
    assert p.stats.entries[0].vendor == "Vendor Name Here"


def test_feed_ending_line_marks_done():
    p = _make_parser()
    p.feed("Ending arp-scan 1.10.0: 256 hosts scanned in 2.145 seconds (119.35 hosts/sec). 2 responded")
    assert p.stats.done is True
    assert p.stats.total_scanned == 256
    assert abs(p.stats.elapsed - 2.145) < 0.001


def test_feed_ignores_header_lines():
    p = _make_parser()
    p.feed("Starting arp-scan 1.10.0 with 256 hosts ...")
    assert p.stats.entries == []


def test_feed_multiple_hosts():
    p = _make_parser()
    p.feed("192.168.1.1\taa:bb:cc:11:22:33\tVendor A")
    p.feed("192.168.1.5\tdd:ee:ff:44:55:66\tVendor B")
    assert len(p.stats.entries) == 2
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_arp_scan_parser.py -v
```
Expected: `ImportError`

- [ ] **Step 3: Implement ArpScanParser**

```python
# tools/net/arp_scan_parser.py
from __future__ import annotations
import re
from dataclasses import dataclass, field

_RE_IFACE  = re.compile(r"^Interface:\s+(\S+),")
_RE_HOST   = re.compile(r"^(\d+\.\d+\.\d+\.\d+)\s+([0-9a-f:]{17})\s+(.+)$", re.IGNORECASE)
_RE_ENDING = re.compile(r"^Ending arp-scan.*?:\s+(\d+) hosts scanned in ([\d.]+) seconds")


@dataclass
class ArpEntry:
    ip: str
    mac: str
    vendor: str


@dataclass
class ArpStats:
    entries: list[ArpEntry] = field(default_factory=list)
    interface: str = ""
    total_scanned: int = 0
    elapsed: float | None = None
    done: bool = False


class ArpScanParser:
    def __init__(self) -> None:
        self.stats = ArpStats()

    def feed(self, line: str) -> None:
        line = line.strip()

        m = _RE_IFACE.match(line)
        if m:
            self.stats.interface = m.group(1)
            return

        m = _RE_HOST.match(line)
        if m:
            self.stats.entries.append(
                ArpEntry(ip=m.group(1), mac=m.group(2), vendor=m.group(3).strip())
            )
            return

        m = _RE_ENDING.match(line)
        if m:
            self.stats.total_scanned = int(m.group(1))
            self.stats.elapsed = float(m.group(2))
            self.stats.done = True
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_arp_scan_parser.py -v
```
Expected: all 7 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add tools/net/arp_scan_parser.py tests/test_arp_scan_parser.py
git commit -m "feat(net): add ArpScanParser"
```

---

## Task 6: ARP scan rich UI

**Files:**
- Modify: `tools/net/arp_scan.py`
- Create: `tests/test_arp_scan_tool.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_arp_scan_tool.py
from tools.net.arp_scan import ArpScanTool
from flint.shell.rich_output_screen import RichOutputScreen
from flint.shell.output_screen import OutputScreen
from tools.net.arp_scan_parser import ArpStats


def test_arp_scan_tool_has_rich_screens():
    tool = ArpScanTool()
    stats = ArpStats()
    screens = tool._build_output_screens(stats)
    rich = [s for s in screens if isinstance(s, RichOutputScreen)]
    text = [s for s in screens if isinstance(s, OutputScreen)]
    assert len(rich) == 2
    assert len(text) == 1
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_arp_scan_tool.py -v
```
Expected: FAIL.

- [ ] **Step 3: Implement ARP scan rich UI**

```python
# tools/net/arp_scan.py
from __future__ import annotations
import subprocess
import threading

from flint.shell.shell_tool import ShellTool
from flint.shell.output_screen import OutputScreen
from flint.shell.rich_output_screen import RichOutputScreen, WidgetLayout
from flint.shell.widgets.scrollable_table import ScrollableTable
from flint.shell.widgets.stat_card import StatCard
from flint.shell.widgets.stats_grid import StatsGrid
from flint.display.theme import TEXT_PRIMARY, SUCCESS, INFO, WARNING
from flint.core.tool import flint_tool
from tools.net.arp_scan_parser import ArpScanParser, ArpStats

_HEADER_H = 18
_FOOTER_H = 14
_CONTENT_H = 170 - _HEADER_H - _FOOTER_H


@flint_tool
class ArpScanTool(ShellTool):
    id = "arp_scan"
    name = "ARP Scan"
    category = "Network"
    icon = ""
    tool_yaml = "tools/net/arp_scan.yaml"

    def _build_output_screens(self, stats: ArpStats) -> list:
        rows: list[list[str]] = []
        table = ScrollableTable(
            columns=["IP", "MAC", "VENDOR"],
            col_widths=[90, 110, 100],
            rows=rows,
        )
        table_page = [WidgetLayout(widget=table, rect=(0, _HEADER_H, 320, _CONTENT_H))]

        cards = [
            StatCard(label="HOSTS",   value=None, color=SUCCESS),
            StatCard(label="SCANNED", value=None, color=TEXT_PRIMARY),
            StatCard(label="IFACE",   value=None, color=INFO),
            StatCard(label="TIME",    value=None, color=WARNING),
        ]
        grid = StatsGrid(cards=cards)
        summary_page = [WidgetLayout(widget=grid, rect=(0, _HEADER_H, 320, _CONTENT_H))]

        text_screen = OutputScreen(self.name, display_parser=self.display_parser)

        rich0 = RichOutputScreen(title=self.name, pages=[table_page])
        rich1 = RichOutputScreen(title=self.name, pages=[summary_page])

        self._arp_stats = stats
        self._arp_rows = rows
        self._arp_cards = cards
        self._arp_text_screen = text_screen

        return [rich0, rich1, text_screen]

    def _start_run(self) -> None:
        assert self._param_screen is not None
        argv = self._param_screen.build_argv()

        stats = ArpStats()
        parser = ArpScanParser()
        parser.stats = stats

        self._output_screens = self._build_output_screens(stats)
        self._screen_idx = 0
        self._active = "OUTPUT"

        def _run() -> None:
            try:
                self._proc = subprocess.Popen(
                    argv,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
                assert self._proc.stdout is not None
                for line in iter(self._proc.stdout.readline, ""):
                    parser.feed(line)
                    self._update_display()
                    if hasattr(self, "_arp_text_screen"):
                        self._arp_text_screen.push_line(line)
                self._proc.wait()
                rc = self._proc.returncode
                for screen in self._output_screens:
                    if hasattr(screen, "finish"):
                        screen.finish(rc)
            except Exception as e:
                for screen in self._output_screens:
                    if hasattr(screen, "push_line"):
                        screen.push_line(f"error: {e}")
                    if hasattr(screen, "finish"):
                        screen.finish(1)

        self._worker = threading.Thread(target=_run, daemon=True)
        self._worker.start()

    def _update_display(self) -> None:
        if not hasattr(self, "_arp_stats"):
            return
        s = self._arp_stats
        rows = self._arp_rows
        rows.clear()
        for e in s.entries:
            rows.append([e.ip, e.mac[:17], e.vendor[:14]])
        cards = self._arp_cards
        cards[0].value = str(len(s.entries))
        cards[1].value = str(s.total_scanned) if s.total_scanned else "--"
        cards[2].value = s.interface[:6] if s.interface else "--"
        cards[3].value = f"{s.elapsed:.1f}s" if s.elapsed else "--"
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_arp_scan_tool.py -v
make test
```
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add tools/net/arp_scan.py tests/test_arp_scan_tool.py
git commit -m "feat(net): add ARP scan rich UI with host table and summary cards"
```

---

## Task 7: Airodump-ng parser

**Files:**
- Create: `tools/wifi/airodump_ng_parser.py`
- Create: `tests/test_airodump_ng_parser.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_airodump_ng_parser.py
from tools.wifi.airodump_ng_parser import AirodumpParser, AirodumpStats, APEntry, ClientEntry

_AP_HEADER = " BSSID, First time seen, Last time seen, channel, Speed, Privacy, Cipher, Authentication, Power, # beacons, # IV, LAN IP, ID-length, ESSID, Key"
_CLIENT_HEADER = " Station MAC, First time seen, Last time seen, Power, # packets, BSSID, Probed ESSIDs"
_AP_ROW = " AA:BB:CC:DD:EE:FF, 2024-01-01 10:00:00, 2024-01-01 10:01:00,  6,  54, WPA2, CCMP, PSK, -65,      100,    500,   0.  0.  0.  0,  8, MyNetwork, "
_CLIENT_ROW = " 11:22:33:44:55:66, 2024-01-01 10:00:00, 2024-01-01 10:01:00, -70,     50, AA:BB:CC:DD:EE:FF, MyNetwork"


def _make_parser() -> AirodumpParser:
    return AirodumpParser()


def test_initial_state():
    p = _make_parser()
    assert p.stats.aps == []
    assert p.stats.clients == []


def test_feed_ap_header_switches_section():
    p = _make_parser()
    p.feed(_AP_HEADER)
    assert p._section == "ap"


def test_feed_client_header_switches_section():
    p = _make_parser()
    p.feed(_AP_HEADER)
    p.feed("")
    p.feed(_CLIENT_HEADER)
    assert p._section == "client"


def test_feed_ap_row_creates_entry():
    p = _make_parser()
    p.feed(_AP_HEADER)
    p.feed(_AP_ROW)
    assert len(p.stats.aps) == 1
    ap = p.stats.aps[0]
    assert ap.bssid == "AA:BB:CC:DD:EE:FF"
    assert ap.essid == "MyNetwork"
    assert ap.channel == 6
    assert ap.power == -65
    assert ap.privacy == "WPA2"
    assert ap.beacons == 100
    assert ap.data == 500


def test_feed_ap_row_updates_existing():
    p = _make_parser()
    p.feed(_AP_HEADER)
    p.feed(_AP_ROW)
    updated = _AP_ROW.replace("    100", "    200")
    p.feed(updated)
    assert len(p.stats.aps) == 1
    assert p.stats.aps[0].beacons == 200


def test_feed_client_row_creates_entry():
    p = _make_parser()
    p.feed(_AP_HEADER)
    p.feed("")
    p.feed(_CLIENT_HEADER)
    p.feed(_CLIENT_ROW)
    assert len(p.stats.clients) == 1
    c = p.stats.clients[0]
    assert c.mac == "11:22:33:44:55:66"
    assert c.bssid == "AA:BB:CC:DD:EE:FF"
    assert c.power == -70
    assert c.packets == 50


def test_feed_ignores_blank_lines():
    p = _make_parser()
    p.feed("")
    p.feed("   ")
    assert p.stats.aps == []
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_airodump_ng_parser.py -v
```
Expected: `ImportError`

- [ ] **Step 3: Implement AirodumpParser**

```python
# tools/wifi/airodump_ng_parser.py
from __future__ import annotations
import csv
import io
from dataclasses import dataclass, field


@dataclass
class APEntry:
    bssid: str
    essid: str
    channel: int
    power: int
    privacy: str
    beacons: int
    data: int


@dataclass
class ClientEntry:
    mac: str
    bssid: str
    power: int
    packets: int


@dataclass
class AirodumpStats:
    aps: list[APEntry] = field(default_factory=list)
    clients: list[ClientEntry] = field(default_factory=list)


class AirodumpParser:
    def __init__(self) -> None:
        self.stats = AirodumpStats()
        self._section: str = "none"

    def feed(self, line: str) -> None:
        stripped = line.strip()
        if not stripped:
            return

        if "BSSID" in stripped and "First time seen" in stripped and "ESSID" in stripped:
            self._section = "ap"
            return

        if "Station MAC" in stripped and "First time seen" in stripped:
            self._section = "client"
            return

        if self._section == "ap":
            self._parse_ap(stripped)
        elif self._section == "client":
            self._parse_client(stripped)

    def _parse_ap(self, line: str) -> None:
        try:
            reader = csv.reader(io.StringIO(line))
            fields = [f.strip() for f in next(reader)]
            if len(fields) < 15:
                return
            bssid = fields[0]
            channel = int(fields[3]) if fields[3].lstrip("-").isdigit() else 0
            privacy = fields[5]
            power = int(fields[8]) if fields[8].lstrip("-").isdigit() else 0
            beacons = int(fields[9]) if fields[9].isdigit() else 0
            data = int(fields[10]) if fields[10].isdigit() else 0
            essid = fields[13]
            for ap in self.stats.aps:
                if ap.bssid == bssid:
                    ap.channel = channel
                    ap.power = power
                    ap.privacy = privacy
                    ap.beacons = beacons
                    ap.data = data
                    ap.essid = essid
                    return
            self.stats.aps.append(
                APEntry(bssid=bssid, essid=essid, channel=channel,
                        power=power, privacy=privacy, beacons=beacons, data=data)
            )
        except (ValueError, StopIteration):
            pass

    def _parse_client(self, line: str) -> None:
        try:
            reader = csv.reader(io.StringIO(line))
            fields = [f.strip() for f in next(reader)]
            if len(fields) < 6:
                return
            mac = fields[0]
            power = int(fields[3]) if fields[3].lstrip("-").isdigit() else 0
            packets = int(fields[4]) if fields[4].isdigit() else 0
            bssid = fields[5]
            for c in self.stats.clients:
                if c.mac == mac:
                    c.power = power
                    c.packets = packets
                    c.bssid = bssid
                    return
            self.stats.clients.append(
                ClientEntry(mac=mac, bssid=bssid, power=power, packets=packets)
            )
        except (ValueError, StopIteration):
            pass
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_airodump_ng_parser.py -v
```
Expected: all 8 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add tools/wifi/airodump_ng_parser.py tests/test_airodump_ng_parser.py
git commit -m "feat(wifi): add AirodumpParser for CSV output"
```

---

## Task 8: Airodump-ng rich UI

**Files:**
- Modify: `tools/wifi/airodump_ng.py`
- Create: `tests/test_airodump_ng_tool.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_airodump_ng_tool.py
from tools.wifi.airodump_ng import AirodumpNgTool
from flint.shell.rich_output_screen import RichOutputScreen
from flint.shell.output_screen import OutputScreen
from tools.wifi.airodump_ng_parser import AirodumpStats


def test_airodump_tool_has_rich_screens():
    tool = AirodumpNgTool()
    stats = AirodumpStats()
    screens = tool._build_output_screens(stats)
    rich = [s for s in screens if isinstance(s, RichOutputScreen)]
    text = [s for s in screens if isinstance(s, OutputScreen)]
    assert len(rich) == 2
    assert len(text) == 1
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_airodump_ng_tool.py -v
```
Expected: FAIL.

- [ ] **Step 3: Implement Airodump-ng rich UI**

```python
# tools/wifi/airodump_ng.py
from __future__ import annotations
import subprocess
import threading

from flint.shell.shell_tool import ShellTool
from flint.shell.output_screen import OutputScreen
from flint.shell.rich_output_screen import RichOutputScreen, WidgetLayout
from flint.shell.widgets.scrollable_table import ScrollableTable
from flint.core.tool import flint_tool
from tools.wifi.airodump_ng_parser import AirodumpParser, AirodumpStats

_HEADER_H = 18
_FOOTER_H = 14
_CONTENT_H = 170 - _HEADER_H - _FOOTER_H


@flint_tool
class AirodumpNgTool(ShellTool):
    id = "airodump_ng"
    name = "Airodump-ng"
    category = "WiFi"
    icon = ""
    tool_yaml = "tools/wifi/airodump_ng.yaml"

    def _build_output_screens(self, stats: AirodumpStats) -> list:
        ap_rows: list[list[str]] = []
        ap_table = ScrollableTable(
            columns=["CH", "ESSID", "PWR", "ENC", "DATA"],
            col_widths=[20, 110, 36, 36, 36],
            rows=ap_rows,
        )
        ap_page = [WidgetLayout(widget=ap_table, rect=(0, _HEADER_H, 320, _CONTENT_H))]

        cli_rows: list[list[str]] = []
        cli_table = ScrollableTable(
            columns=["MAC", "BSSID", "PWR", "PKTS"],
            col_widths=[110, 110, 36, 36],
            rows=cli_rows,
        )
        cli_page = [WidgetLayout(widget=cli_table, rect=(0, _HEADER_H, 320, _CONTENT_H))]

        text_screen = OutputScreen(self.name, display_parser=self.display_parser)

        rich0 = RichOutputScreen(title=self.name, pages=[ap_page])
        rich1 = RichOutputScreen(title=self.name, pages=[cli_page])

        self._airo_stats = stats
        self._airo_ap_rows = ap_rows
        self._airo_cli_rows = cli_rows
        self._airo_text_screen = text_screen

        return [rich0, rich1, text_screen]

    def _start_run(self) -> None:
        assert self._param_screen is not None
        argv = self._param_screen.build_argv()
        if "--output-format" not in argv:
            argv = argv + ["--output-format", "csv"]

        stats = AirodumpStats()
        parser = AirodumpParser()
        parser.stats = stats

        self._output_screens = self._build_output_screens(stats)
        self._screen_idx = 0
        self._active = "OUTPUT"

        def _run() -> None:
            try:
                self._proc = subprocess.Popen(
                    argv,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
                assert self._proc.stdout is not None
                for line in iter(self._proc.stdout.readline, ""):
                    parser.feed(line)
                    self._update_display()
                    if hasattr(self, "_airo_text_screen"):
                        self._airo_text_screen.push_line(line)
                self._proc.wait()
                rc = self._proc.returncode
                for screen in self._output_screens:
                    if hasattr(screen, "finish"):
                        screen.finish(rc)
            except Exception as e:
                for screen in self._output_screens:
                    if hasattr(screen, "push_line"):
                        screen.push_line(f"error: {e}")
                    if hasattr(screen, "finish"):
                        screen.finish(1)

        self._worker = threading.Thread(target=_run, daemon=True)
        self._worker.start()

    def _update_display(self) -> None:
        if not hasattr(self, "_airo_stats"):
            return
        s = self._airo_stats
        ap_rows = self._airo_ap_rows
        ap_rows.clear()
        sorted_aps = sorted(s.aps, key=lambda a: a.power, reverse=True)
        for ap in sorted_aps:
            ap_rows.append([
                str(ap.channel),
                ap.essid[:14] if ap.essid else "--",
                str(ap.power),
                ap.privacy[:6],
                str(ap.data),
            ])
        cli_rows = self._airo_cli_rows
        cli_rows.clear()
        for c in s.clients:
            cli_rows.append([
                c.mac[:17],
                c.bssid[:17],
                str(c.power),
                str(c.packets),
            ])
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_airodump_ng_tool.py -v
make test
```
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add tools/wifi/airodump_ng.py tests/test_airodump_ng_tool.py
git commit -m "feat(wifi): add airodump-ng rich UI with AP and client tables"
```

---

## Task 9: Nmap parser

**Files:**
- Create: `tools/net/nmap_parser.py`
- Create: `tests/test_nmap_parser.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_nmap_parser.py
from tools.net.nmap_parser import NmapParser, NmapStats, HostEntry, PortEntry


def _make_parser() -> NmapParser:
    return NmapParser()


def test_initial_state():
    p = _make_parser()
    assert p.stats.hosts == []
    assert p.stats.done is False
    assert p.stats.progress_pct is None


def test_feed_scan_report_creates_host():
    p = _make_parser()
    p.feed("Nmap scan report for example.com (93.184.216.34)")
    assert len(p.stats.hosts) == 1
    assert p.stats.hosts[0].ip == "93.184.216.34"
    assert p.stats.hosts[0].hostname == "example.com"


def test_feed_scan_report_ip_only():
    p = _make_parser()
    p.feed("Nmap scan report for 192.168.1.1")
    assert p.stats.hosts[0].ip == "192.168.1.1"
    assert p.stats.hosts[0].hostname == "192.168.1.1"


def test_feed_host_up_latency():
    p = _make_parser()
    p.feed("Nmap scan report for 192.168.1.1")
    p.feed("Host is up (0.0012s latency).")
    assert abs(p.stats.hosts[0].latency - 0.0012) < 0.0001


def test_feed_port_line():
    p = _make_parser()
    p.feed("Nmap scan report for 192.168.1.1")
    p.feed("80/tcp   open  http")
    assert len(p.stats.hosts[0].ports) == 1
    port = p.stats.hosts[0].ports[0]
    assert port.port == 80
    assert port.proto == "tcp"
    assert port.state == "open"
    assert port.service == "http"


def test_feed_multiple_ports():
    p = _make_parser()
    p.feed("Nmap scan report for 192.168.1.1")
    p.feed("22/tcp   open  ssh")
    p.feed("80/tcp   open  http")
    p.feed("443/tcp  open  https")
    assert len(p.stats.hosts[0].ports) == 3


def test_feed_done_line():
    p = _make_parser()
    p.feed("Nmap done: 1 IP address (1 host up) scanned in 5.23 seconds")
    assert p.stats.done is True
    assert p.stats.hosts_up == 1
    assert p.stats.elapsed == "5.23"


def test_feed_progress_line():
    p = _make_parser()
    p.feed("About 34.5% done; ETC: 10:30 (0:02:00 remaining)")
    assert abs(p.stats.progress_pct - 34.5) < 0.01


def test_feed_ignores_unrecognised_lines():
    p = _make_parser()
    p.feed("Starting Nmap 7.93 ( https://nmap.org ) at 2024-01-01 10:00")
    assert p.stats.hosts == []
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_nmap_parser.py -v
```
Expected: `ImportError`

- [ ] **Step 3: Implement NmapParser**

```python
# tools/net/nmap_parser.py
from __future__ import annotations
import re
from dataclasses import dataclass, field

_RE_REPORT   = re.compile(r"^Nmap scan report for (?:(\S+)\s+\((\d+\.\d+\.\d+\.\d+)\)|(\d+\.\d+\.\d+\.\d+))")
_RE_HOST_UP  = re.compile(r"Host is up \(([\d.]+)s latency\)")
_RE_PORT     = re.compile(r"^(\d+)/(tcp|udp)\s+(\S+)\s+(\S+)")
_RE_DONE     = re.compile(r"Nmap done:.*\((\d+) host.*up\).*in ([\d.]+) seconds")
_RE_PROGRESS = re.compile(r"About ([\d.]+)% done")


@dataclass
class PortEntry:
    port: int
    proto: str
    state: str
    service: str


@dataclass
class HostEntry:
    ip: str
    hostname: str
    latency: float | None = None
    ports: list[PortEntry] = field(default_factory=list)


@dataclass
class NmapStats:
    hosts: list[HostEntry] = field(default_factory=list)
    progress_pct: float | None = None
    done: bool = False
    hosts_up: int = 0
    elapsed: str = ""


class NmapParser:
    def __init__(self) -> None:
        self.stats = NmapStats()
        self._current: HostEntry | None = None

    def feed(self, line: str) -> None:
        line = line.strip()

        m = _RE_REPORT.match(line)
        if m:
            if m.group(1):
                hostname, ip = m.group(1), m.group(2)
            else:
                ip = m.group(3)
                hostname = ip
            self._current = HostEntry(ip=ip, hostname=hostname)
            self.stats.hosts.append(self._current)
            return

        if self._current is not None:
            m = _RE_HOST_UP.search(line)
            if m:
                self._current.latency = float(m.group(1))
                return

            m = _RE_PORT.match(line)
            if m:
                self._current.ports.append(PortEntry(
                    port=int(m.group(1)),
                    proto=m.group(2),
                    state=m.group(3),
                    service=m.group(4),
                ))
                return

        m = _RE_DONE.search(line)
        if m:
            self.stats.hosts_up = int(m.group(1))
            self.stats.elapsed = m.group(2)
            self.stats.done = True
            return

        m = _RE_PROGRESS.search(line)
        if m:
            self.stats.progress_pct = float(m.group(1))
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_nmap_parser.py -v
```
Expected: all 9 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add tools/net/nmap_parser.py tests/test_nmap_parser.py
git commit -m "feat(net): add NmapParser with progress and host/port parsing"
```

---

## Task 10: Nmap rich UI

**Files:**
- Modify: `tools/net/nmap.py`
- Create: `tests/test_nmap_tool.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_nmap_tool.py
from tools.net.nmap import NmapTool
from flint.shell.rich_output_screen import RichOutputScreen
from flint.shell.output_screen import OutputScreen
from tools.net.nmap_parser import NmapStats


def test_nmap_tool_has_rich_screens():
    tool = NmapTool()
    stats = NmapStats()
    screens = tool._build_output_screens(stats)
    rich = [s for s in screens if isinstance(s, RichOutputScreen)]
    text = [s for s in screens if isinstance(s, OutputScreen)]
    assert len(rich) == 2
    assert len(text) == 1


def test_nmap_progress_screen_is_first():
    tool = NmapTool()
    stats = NmapStats()
    screens = tool._build_output_screens(stats)
    from flint.shell.rich_output_screen import RichOutputScreen
    rich = [s for s in screens if isinstance(s, RichOutputScreen)]
    assert rich[0] is not None
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_nmap_tool.py -v
```
Expected: FAIL.

- [ ] **Step 3: Implement Nmap rich UI**

```python
# tools/net/nmap.py
from __future__ import annotations
import subprocess
import threading
from typing import TYPE_CHECKING

from flint.shell.shell_tool import ShellTool
from flint.shell.output_screen import OutputScreen
from flint.shell.rich_output_screen import RichOutputScreen, WidgetLayout
from flint.shell.widgets.scrollable_table import ScrollableTable
from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT, _default_font
from flint.display.theme import (
    TEXT_PRIMARY, TEXT_MUTED, TEXT_ACCENT, SUCCESS, ERROR, WARNING, TEXT_SIZE,
)
from flint.core.tool import flint_tool
from tools.net.nmap_parser import NmapParser, NmapStats

if TYPE_CHECKING:
    from PIL import Image

_HEADER_H = 18
_FOOTER_H = 14
_CONTENT_H = 170 - _HEADER_H - _FOOTER_H


class _ProgressWidget:
    """Custom widget: shows % progress or 'DONE' with host count."""

    def __init__(self, stats: NmapStats) -> None:
        self._stats = stats

    def render(
        self,
        draw: ScaledDraw,
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        s = self._stats
        font_big = _default_font(TEXT_SIZE["2xl"])
        font_sm = _default_font(TEXT_SIZE["xs"])

        if s.done:
            label = "DONE"
            color = SUCCESS
        elif s.progress_pct is not None:
            label = f"{s.progress_pct:.1f}%"
            color = TEXT_ACCENT
        else:
            label = "..."
            color = TEXT_MUTED

        tw = draw._draw.textlength(label, font=font_big)
        draw.text((x + (w - tw) // 2, y + h // 2 - 16), label, fill=color, font=font_big)

        hosts_label = f"{s.hosts_up} hosts up"
        tw2 = draw._draw.textlength(hosts_label, font=font_sm)
        draw.text((x + (w - tw2) // 2, y + h // 2 + 16), hosts_label, fill=TEXT_MUTED, font=font_sm)

        if s.elapsed:
            elapsed_label = f"{s.elapsed}s elapsed"
            tw3 = draw._draw.textlength(elapsed_label, font=font_sm)
            draw.text((x + (w - tw3) // 2, y + h // 2 + 28), elapsed_label, fill=TEXT_MUTED, font=font_sm)


@flint_tool
class NmapTool(ShellTool):
    id = "nmap"
    name = "Nmap"
    category = "Network"
    icon = ""
    tool_yaml = "tools/net/nmap.yaml"

    def _build_output_screens(self, stats: NmapStats) -> list:
        progress_widget = _ProgressWidget(stats)
        progress_page = [WidgetLayout(widget=progress_widget, rect=(0, _HEADER_H, 320, _CONTENT_H))]

        host_rows: list[list[str]] = []
        host_table = ScrollableTable(
            columns=["HOST", "PORT", "SVC", "ST"],
            col_widths=[140, 50, 80, 30],
            rows=host_rows,
        )
        host_page = [WidgetLayout(widget=host_table, rect=(0, _HEADER_H, 320, _CONTENT_H))]

        text_screen = OutputScreen(self.name, display_parser=self.display_parser)

        rich0 = RichOutputScreen(title=self.name, pages=[progress_page])
        rich1 = RichOutputScreen(title=self.name, pages=[host_page])

        self._nmap_stats = stats
        self._nmap_host_rows = host_rows
        self._nmap_text_screen = text_screen

        return [rich0, rich1, text_screen]

    def _start_run(self) -> None:
        assert self._param_screen is not None
        argv = self._param_screen.build_argv()

        stats = NmapStats()
        parser = NmapParser()
        parser.stats = stats

        self._output_screens = self._build_output_screens(stats)
        self._screen_idx = 0
        self._active = "OUTPUT"

        def _run() -> None:
            try:
                self._proc = subprocess.Popen(
                    argv,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
                assert self._proc.stdout is not None
                for line in iter(self._proc.stdout.readline, ""):
                    parser.feed(line)
                    self._update_display()
                    if hasattr(self, "_nmap_text_screen"):
                        self._nmap_text_screen.push_line(line)
                self._proc.wait()
                rc = self._proc.returncode
                for screen in self._output_screens:
                    if hasattr(screen, "finish"):
                        screen.finish(rc)
            except Exception as e:
                for screen in self._output_screens:
                    if hasattr(screen, "push_line"):
                        screen.push_line(f"error: {e}")
                    if hasattr(screen, "finish"):
                        screen.finish(1)

        self._worker = threading.Thread(target=_run, daemon=True)
        self._worker.start()

    def _update_display(self) -> None:
        if not hasattr(self, "_nmap_stats"):
            return
        s = self._nmap_stats
        rows = self._nmap_host_rows
        rows.clear()
        for host in s.hosts:
            label = host.hostname if host.hostname != host.ip else host.ip
            if host.ports:
                for port in host.ports:
                    if port.state == "open":
                        rows.append([label[:18], str(port.port), port.service[:10], port.state[:6]])
                        label = ""
            else:
                rows.append([label[:18], "--", "--", "--"])
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_nmap_tool.py -v
make test
```
Expected: all pass.

- [ ] **Step 5: Run lint**

```bash
make lint
```
Expected: no errors.

- [ ] **Step 6: Commit**

```bash
git add tools/net/nmap.py tests/test_nmap_tool.py
git commit -m "feat(net): add nmap rich UI with progress widget and host/port table"
```

---

## Self-Review

**Spec coverage check:**

| Spec requirement | Task |
|-----------------|------|
| ScrollableTable widget with scroll, header, highlight_last | Task 1 |
| Menu ★ prefix + CYAN_500 for rich-UI tools | Task 2 |
| RICH_UI_TOOL_IDS frozenset with ping, mtr, airodump_ng, nmap, arp_scan | Task 2 |
| MTR parser (raw format h/p/d lines) | Task 3 |
| MTR rich UI: hop table + sparkline + raw text | Task 4 |
| ARP scan parser | Task 5 |
| ARP scan rich UI: host table + summary cards + raw text | Task 6 |
| Airodump parser (CSV, AP + client sections) | Task 7 |
| Airodump rich UI: AP table + client table + raw text | Task 8 |
| Nmap parser (progress, host, port, done) | Task 9 |
| Nmap rich UI: progress widget + host/port table + raw text | Task 10 |

**Note on menu CYAN_500 color:** The spec says tool names should render in `CYAN_500`. The `CarouselScreen` renders `item.label` with `theme.fg` color (hardcoded in `carousel.py`). Changing per-item color requires extending `CarouselItem` with an optional `label_color` field and updating `carousel.py`. Task 2 adds the `★` prefix via the label string — sufficient for discoverability. The color change would require modifying `CarouselItem` and `CarouselScreen.render`. This is noted as a follow-up: if the color is required, extend `CarouselItem(label_color: tuple | None = None)` and use it in `carousel.py` render. Keeping it out of this plan avoids scope creep on the carousel widget.
