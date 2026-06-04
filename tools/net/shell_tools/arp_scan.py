from __future__ import annotations
import subprocess
import threading

from flint.shell.shell_tool import ShellTool
from flint.ui.screens.output_screen import OutputScreen
from flint.ui.screens.rich_output_screen import RichOutputScreen, WidgetLayout
from flint.ui.widgets.scrollable_table import ScrollableTable
from flint.ui.widgets.stat_card import StatCard
from flint.ui.widgets.stats_grid import StatsGrid
from flint.display.theme import TEXT_PRIMARY, SUCCESS, INFO, WARNING
from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.core.tool import flint_tool
from tools.net.shell_tools.arp_scan_parser import ArpScanParser, ArpStats

_HEADER_H = 18
_FOOTER_H = 14
_CONTENT_H = DISPLAY_HEIGHT - _HEADER_H - _FOOTER_H


@flint_tool
class ArpScanTool(ShellTool):
    id = "arp_scan"
    name = "ARP Scan"
    category = "Network"
    icon = ""
    tool_yaml = "tools/net/shell_tools/arp_scan.yaml"

    def _build_output_screens(self, stats: ArpStats) -> list:
        rows: list[list[str]] = []
        table = ScrollableTable(
            columns=["IP", "MAC", "VENDOR"],
            col_widths=[90, 110, 100],
            rows=rows,
        )
        table_page = [WidgetLayout(widget=table, rect=(0, _HEADER_H, DISPLAY_WIDTH, _CONTENT_H))]

        cards = [
            StatCard(label="HOSTS",   value=None, color=SUCCESS),
            StatCard(label="SCANNED", value=None, color=TEXT_PRIMARY),
            StatCard(label="IFACE",   value=None, color=INFO),
            StatCard(label="TIME",    value=None, color=WARNING),
        ]
        grid = StatsGrid(cards=cards)
        summary_page = [WidgetLayout(widget=grid, rect=(0, _HEADER_H, DISPLAY_WIDTH, _CONTENT_H))]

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
