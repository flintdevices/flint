from __future__ import annotations

from typing import TYPE_CHECKING

from flint.config import DISPLAY_HEIGHT, DISPLAY_WIDTH
from flint.core.tool import flint_tool
from flint.shell.shell_tool import ShellTool
from flint.ui.key_hints import HINT_H
from pixie.screens.output_screen import OutputScreen
from pixie.screens.rich_output_screen import HEADER_H, RichOutputScreen, WidgetLayout
from pixie.widgets.scrollable_table import ScrollableTable

if TYPE_CHECKING:
    from flint.core.context import FlintContext

# ADR-0020: pages are laid out against RichOutputScreen's own header/footer
# rather than redeclaring those literals here.
_CONTENT_H = DISPLAY_HEIGHT - HEADER_H - HINT_H


@flint_tool
class BleScanTool(ShellTool):
    """Passive BLE device discovery via `hcitool lescan --duplicates`.

    NOTE: `hcitool lescan` does not report RSSI — that requires parsing raw
    HCI events via `hcidump`/`btmon`, which is out of scope for this tool.
    The RSSI column therefore always shows "--"; a follow-up issue should
    wire real RSSI capture before a SignalMeter reading becomes meaningful.
    """

    id = "ble_scan"
    name = "BLE Scan"
    category = "Bluetooth"
    icon = ""  # fa-bluetooth-b
    help_text = """\
Passive BLE device scanner (hcitool lescan --duplicates).

Discovers nearby BLE devices by address and advertised name.

# Controls
OK      Start scan / stop scan (resume with OK again)
4       Clear list
ESC     Exit (stops the scan)
"""
    tool_yaml = "tools/bluetooth/ble_scan.yaml"

    def __init__(self) -> None:
        super().__init__()
        self._rows: list[list[str]] = []
        self._row_by_addr: dict[str, int] = {}
        self._text_screen: OutputScreen | None = None

    def deinit(self, ctx: "FlintContext") -> None:
        super().deinit(ctx)
        self._rows.clear()
        self._row_by_addr.clear()
        self._text_screen = None

    def _build_argv(self) -> list[str]:
        """argv only — no shell string. Overridden per ADR-0011, not _start_run."""
        return ["hcitool", "lescan", "--duplicates"]

    def _build_screens(self) -> list:
        table = ScrollableTable(
            columns=["ADDRESS", "NAME", "RSSI"],
            col_widths=[130, 120, 60],
            rows=self._rows,
        )
        page = [WidgetLayout(widget=table, rect=(0, HEADER_H, DISPLAY_WIDTH, _CONTENT_H))]
        rich = RichOutputScreen(title=self.name, pages=[page])
        text_screen = OutputScreen(self.name, display_parser=self.display_parser)
        self._text_screen = text_screen
        return [rich, text_screen]

    def _make_run_config(self):
        self._rows.clear()
        self._row_by_addr.clear()
        screens = self._build_screens()

        def on_line(line: str) -> None:
            self._feed_line(line)
            if self._text_screen is not None:
                self._text_screen.push_line(line)

        return self._build_argv(), screens, on_line

    def _feed_line(self, line: str) -> None:
        """Parse one `hcitool lescan --duplicates` line into a table row.

        Typical output:
            LE Scan ...
            AA:BB:CC:DD:EE:FF Some Device Name
            AA:BB:CC:DD:EE:FF (unknown)
        """
        line = line.strip()
        if not line or line.startswith("LE Scan"):
            return

        parts = line.split(None, 1)
        addr = parts[0]
        if addr.count(":") != 5:
            return

        name = parts[1].strip() if len(parts) > 1 else ""
        if not name or name == "(unknown)":
            name = "Unknown"

        row = [addr, name[:18], "--"]
        idx = self._row_by_addr.get(addr)
        if idx is not None:
            self._rows[idx] = row
        else:
            self._row_by_addr[addr] = len(self._rows)
            self._rows.append(row)

    def on_key(self, ctx: "FlintContext", key: str) -> str | tuple | None:
        # KEY1 clears the live list while the scan is running/output is shown.
        # Not handled by the ShellTool base class, so intercept it here rather
        # than touching _start_run (ADR-0011).
        if self._active == "OUTPUT" and key == "KEY1":
            self._rows.clear()
            self._row_by_addr.clear()
            return None
        return super().on_key(ctx, key)
