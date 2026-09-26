from __future__ import annotations

from flint.shell.shell_tool import ShellTool
from pixie.screens.output_screen import OutputScreen
from pixie.screens.rich_output_screen import RichOutputScreen, WidgetLayout, HEADER_H
from pixie.widgets.scrollable_table import ScrollableTable
from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.ui.key_hints import HINT_H
from flint.ui.theme import Theme
from tools.wifi.shell_tools.airodump_ng_parser import AirodumpParser, AirodumpStats

# ADR-0020: tracks RichOutputScreen's own header/footer instead of duplicating
# the literals — these pages are laid out against that screen's chrome.
_HEADER_H = HEADER_H
_FOOTER_H = HINT_H
_CONTENT_H = DISPLAY_HEIGHT - _HEADER_H - _FOOTER_H


@flint_tool
class AirodumpNgTool(ShellTool):
    id = "airodump_ng"
    name = "Airodump-ng"
    category = "WiFi"
    icon = ""
    help_text = """\
802.11 packet capture and network scanner.

# Controls
OK      Run / stop
BACK    Exit
"""
    tool_yaml = "tools/wifi/shell_tools/airodump_ng.yaml"

    def _make_screens(self, stats: AirodumpStats) -> list:
        ap_rows: list[list[str]] = []
        ap_table = ScrollableTable(
            columns=["CH", "ESSID", "PWR", "ENC", "DATA"],
            col_widths=[20, 110, 36, 36, 36],
            rows=ap_rows,
        )
        ap_page = [WidgetLayout(widget=ap_table, rect=(0, _HEADER_H, DISPLAY_WIDTH, _CONTENT_H))]

        # MAC/BSSID column widths derived from the live font instead of flat
        # pixel literals tuned against the old 9px font — at 12px (ADR-0020)
        # a fixed-format address ("00:11:22:33:44:55", 17 chars) no longer
        # fit in 110px and bled into the next column.
        mac_w = int(_default_font(Theme().font_size_xs).getlength("00:11:22:33:44:55")) + 8
        cli_rows: list[list[str]] = []
        cli_table = ScrollableTable(
            columns=["MAC", "BSSID", "PWR", "PKTS"],
            col_widths=[mac_w, mac_w, 36, 36],
            rows=cli_rows,
        )
        cli_page = [WidgetLayout(widget=cli_table, rect=(0, _HEADER_H, DISPLAY_WIDTH, _CONTENT_H))]

        text_screen = OutputScreen(self.name, display_parser=self.display_parser)

        rich0 = RichOutputScreen(title=self.name, pages=[ap_page])
        rich1 = RichOutputScreen(title=self.name, pages=[cli_page])

        self._airo_stats = stats
        self._airo_ap_rows = ap_rows
        self._airo_cli_rows = cli_rows
        self._airo_text_screen = text_screen

        return [rich0, rich1, text_screen]

    def _make_run_config(self):
        argv = self._param_screen.build_argv()

        stats = AirodumpStats()
        parser = AirodumpParser()
        parser.stats = stats

        screens = self._make_screens(stats)

        def on_line(line: str) -> None:
            parser.feed(line)
            self._update_display()
            if hasattr(self, "_airo_text_screen"):
                self._airo_text_screen.push_line(line)

        return argv, screens, on_line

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
