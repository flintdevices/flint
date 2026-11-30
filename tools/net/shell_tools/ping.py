from __future__ import annotations
from typing import TYPE_CHECKING

from flint.shell.shell_tool import ShellTool
from pixie.screens.output_screen import OutputScreen
from pixie.screens.rich_output_screen import RichOutputScreen, WidgetLayout, HEADER_H
from pixie.widgets.stats_grid import StatsGrid
from pixie.widgets.stat_card import StatCard
from pixie.widgets.sparkline import Sparkline
from pixie.widgets.line_chart import LineChart
from flint.display.theme import WARNING, ERROR, SUCCESS
from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.core.tool import flint_tool
from flint.ui.key_hints import HINT_H
from flint.ui.theme import Theme
from tools.net.shell_tools.ping_parser import PingParser, PingStats

if TYPE_CHECKING:
    pass

# ADR-0020: tracks RichOutputScreen's own header/footer instead of duplicating
# the literals — these pages are laid out against that screen's chrome.
_HEADER_H = HEADER_H
_FOOTER_H = HINT_H
_CONTENT_H = DISPLAY_HEIGHT - _HEADER_H - _FOOTER_H


@flint_tool
class PingTool(ShellTool):
    id = "ping"
    icon = chr(0xF4D7)  # fa-route
    help_text = """\
Send ICMP echo requests to a host.

# Controls
OK      Run / stop
ESC     Exit
"""
    tool_yaml = "tools/net/shell_tools/ping.yaml"

    def _make_screens(self, stats: PingStats) -> list:
        cards = [
            StatCard(label="AVG",    value=None, color=Theme().fg),
            StatCard(label="JITTER", value=None, color=WARNING),
            StatCard(label="LOSS",   value=None, color=ERROR),
            StatCard(label="PKTS",   value=None, color=SUCCESS),
        ]
        spark = Sparkline(samples=stats.samples)
        grid = StatsGrid(cards=cards)
        stats_page = [
            WidgetLayout(widget=grid,  rect=(0, _HEADER_H, 200, _CONTENT_H)),
            WidgetLayout(widget=spark, rect=(200, _HEADER_H, 120, _CONTENT_H)),
        ]

        chart = LineChart(samples=stats.samples, label="ms")
        chart_page = [
            WidgetLayout(widget=chart, rect=(0, _HEADER_H, DISPLAY_WIDTH, _CONTENT_H)),
        ]

        text_screen = OutputScreen(self.name, display_parser=self.display_parser)

        rich0 = RichOutputScreen(title=self.name, pages=[stats_page])
        rich1 = RichOutputScreen(title=self.name, pages=[chart_page])

        self._ping_stats = stats
        self._ping_cards = cards
        self._ping_rich_screens = [rich0, rich1]
        self._ping_text_screen = text_screen

        return [rich0, rich1, text_screen]

    def _make_run_config(self):
        argv = self._param_screen.build_argv()

        host = argv[-1] if argv else "?"
        stats = PingStats(host=host)
        parser = PingParser(host=host)
        parser.stats = stats

        screens = self._make_screens(stats)

        def on_line(line: str) -> None:
            parser.feed(line)
            self._update_cards()
            if hasattr(self, "_ping_text_screen"):
                self._ping_text_screen.push_line(line)

        return argv, screens, on_line

    def _update_cards(self) -> None:
        if not hasattr(self, "_ping_cards") or not hasattr(self, "_ping_stats"):
            return
        s = self._ping_stats
        cards = self._ping_cards
        avg = f"{s.rtt_avg:.0f}ms" if s.rtt_avg else (
            f"{s.samples[-1]:.0f}ms" if s.samples else None
        )
        cards[0].value = avg
        cards[1].value = f"{s.jitter:.1f}ms" if s.jitter else None
        cards[2].value = f"{s.loss_pct:.0f}%" if s.sent else None
        cards[3].value = f"{s.received}/{s.sent}" if s.sent else None
