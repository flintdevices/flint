from __future__ import annotations

from typing import TYPE_CHECKING

from flint.config import DISPLAY_HEIGHT, DISPLAY_WIDTH
from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.shell.shell_tool import ShellTool
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_alert, draw_tool_header
from pixie.keys import KEY1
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
    name = N_("BLE Scan")
    category = N_("Bluetooth")
    icon = ""  # fa-bluetooth-b
    help_text = N_("""\
Passive BLE device scanner (hcitool lescan --duplicates).

Discovers nearby BLE devices by address and advertised name.

# Controls
OK      Start scan / stop scan (resume with OK again)
4       Clear list
ESC     Exit (stops the scan)
""")
    tool_yaml = "tools/bluetooth/ble_scan.yaml"

    def __init__(self) -> None:
        super().__init__()
        self._rows: list[list[str]] = []
        self._row_by_addr: dict[str, int] = {}
        self._text_screen: OutputScreen | None = None
        self._unavailable: bool = False

    def init(self, ctx: "FlintContext") -> None:
        # DeviceCapabilities.has_ble (ADR-0001/flint/hal/capabilities.py) is
        # a board-level fact — no HAL port/radio call needed, unlike
        # nrf24_mousejack.py's per-scan ctx.hal.nrf24_capabilities() check.
        if not getattr(ctx.capabilities, "has_ble", False):
            self._ctx = ctx
            self._unavailable = True
            return
        self._unavailable = False
        super().init(ctx)

    def deinit(self, ctx: "FlintContext") -> None:
        if not self._unavailable:
            super().deinit(ctx)
        self._rows.clear()
        self._row_by_addr.clear()
        self._text_screen = None

    def _build_argv(self) -> list[str]:
        """argv only — no shell string. Overridden per ADR-0011, not _start_run."""
        return ["hcitool", "lescan", "--duplicates"]

    def _build_screens(self) -> list:
        table = ScrollableTable(
            columns=[tr("ADDRESS"), tr("NAME"), tr("RSSI")],
            col_widths=[130, 120, 60],
            rows=self._rows,
        )
        page = [WidgetLayout(widget=table, rect=(0, HEADER_H, DISPLAY_WIDTH, _CONTENT_H))]
        # KEY1 ("4") clears the list — advertised here since RichOutputScreen
        # owns this screen's footer (ADR-0011); on_key() below is what
        # actually handles the key.
        rich = RichOutputScreen(title=tr(self.name), pages=[page], extra_hints=[("4", tr("Clear"))])
        text_screen = OutputScreen(tr(self.name), display_parser=self.display_parser)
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
            name = tr("Unknown")

        row = [addr, name[:18], "--"]
        idx = self._row_by_addr.get(addr)
        if idx is not None:
            self._rows[idx] = row
        else:
            self._row_by_addr[addr] = len(self._rows)
            self._rows.append(row)

    def on_key(self, ctx: "FlintContext", key: str) -> str | tuple | None:
        if self._unavailable:
            return "BACK" if key == "BACK" else None
        # Clear-list slot clears the live list while the scan is running/output
        # is shown. Not handled by the ShellTool base class, so intercept it
        # here rather than touching _start_run (ADR-0011).
        if self._active == "OUTPUT" and key == KEY1:
            self._rows.clear()
            self._row_by_addr.clear()
            return None
        return super().on_key(ctx, key)

    def render(self, draw, img, theme=None) -> None:
        if self._unavailable:
            draw_tool_header(draw, img, tr(self.name))
            draw_alert(
                img,
                (4, HEADER_H + 4, img.width - 4, HEADER_H + 40),
                tr("Bluetooth hardware not available on this board."),
                draw=draw,
                variant="warning",
            )
            render_key_hints(draw, img, hints=[("ESC", tr("Exit"))])
            return
        super().render(draw, img, theme)
