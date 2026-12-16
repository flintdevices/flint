from __future__ import annotations

from flint.core.i18n import N_, tr
from flint.shell.shell_tool import ShellTool
from pixie.screens.output_screen import OutputScreen
from pixie.screens.rich_output_screen import RichOutputScreen, WidgetLayout, HEADER_H
from pixie.widgets.scrollable_table import ScrollableTable
from pixie.widgets.stat_card import StatCard
from pixie.widgets.stats_grid import StatsGrid
from flint.display.config import _default_font
from flint.display.theme import SUCCESS, INFO, WARNING
from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.core.tool import flint_tool
from flint.ui.key_hints import HINT_H
from flint.ui.theme import Theme
from tools.net.shell_tools.arp_scan_parser import ArpScanParser, ArpStats

# ADR-0020: tracks RichOutputScreen's own header/footer instead of duplicating
# the literals — these pages are laid out against that screen's chrome.
_HEADER_H = HEADER_H
_FOOTER_H = HINT_H
_CONTENT_H = DISPLAY_HEIGHT - _HEADER_H - _FOOTER_H


@flint_tool
class ArpScanTool(ShellTool):
    id = "arp_scan"
    name = N_("Arp Scan")
    category = N_("Network")
    icon = ""
    help_text = N_("""\
Discovers hosts on the LAN using ARP requests.

# Controls
OK      Run scan
ESC     Exit
""")
    tool_yaml = "tools/net/shell_tools/arp_scan.yaml"

    def _make_screens(self, stats: ArpStats) -> list:
        rows: list[list[str]] = []
        # IP/MAC column widths derived from the live font instead of flat
        # pixel literals tuned against the old 9px font — at 12px (ADR-0020)
        # a full IP ("255.255.255.255", 15 chars) or MAC
        # ("00:11:22:33:44:55", 17 chars) no longer reliably fit and bled
        # into the next column.
        xs_font = _default_font(Theme().font_size_xs)
        ip_w = int(xs_font.getlength("255.255.255.255")) + 8
        mac_w = int(xs_font.getlength("00:11:22:33:44:55")) + 8
        table = ScrollableTable(
            columns=[tr("IP"), tr("MAC"), tr("VENDOR")],
            col_widths=[ip_w, mac_w, DISPLAY_WIDTH - ip_w - mac_w - 8],
            rows=rows,
        )
        table_page = [WidgetLayout(widget=table, rect=(0, _HEADER_H, DISPLAY_WIDTH, _CONTENT_H))]

        cards = [
            StatCard(label=tr("HOSTS"),   value=None, color=SUCCESS),
            StatCard(label=tr("SCANNED"), value=None, color=Theme().fg),
            StatCard(label=tr("IFACE"),   value=None, color=INFO),
            StatCard(label=tr("TIME"),    value=None, color=WARNING),
        ]
        grid = StatsGrid(cards=cards)
        summary_page = [WidgetLayout(widget=grid, rect=(0, _HEADER_H, DISPLAY_WIDTH, _CONTENT_H))]

        title = tr(type(self).name)
        text_screen = OutputScreen(title, display_parser=self.display_parser)

        rich0 = RichOutputScreen(title=title, pages=[table_page])
        rich1 = RichOutputScreen(title=title, pages=[summary_page])

        self._arp_stats = stats
        self._arp_rows = rows
        self._arp_cards = cards
        self._arp_text_screen = text_screen

        return [rich0, rich1, text_screen]

    def _make_run_config(self):
        argv = self._param_screen.build_argv()

        stats = ArpStats()
        parser = ArpScanParser()
        parser.stats = stats

        screens = self._make_screens(stats)

        def on_line(line: str) -> None:
            parser.feed(line)
            self._update_display()
            if hasattr(self, "_arp_text_screen"):
                self._arp_text_screen.push_line(line)

        return argv, screens, on_line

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
