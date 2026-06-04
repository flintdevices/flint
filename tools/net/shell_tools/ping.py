from __future__ import annotations
import subprocess
import threading
from typing import TYPE_CHECKING

from flint.shell.shell_tool import ShellTool
from flint.ui.screens.output_screen import OutputScreen
from flint.ui.screens.rich_output_screen import RichOutputScreen, WidgetLayout
from flint.ui.widgets.stats_grid import StatsGrid
from flint.ui.widgets.stat_card import StatCard
from flint.ui.widgets.sparkline import Sparkline
from flint.ui.widgets.line_chart import LineChart
from flint.display.theme import TEXT_PRIMARY, WARNING, ERROR, SUCCESS
from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.core.tool import flint_tool
from tools.net.shell_tools.ping_parser import PingParser, PingStats

if TYPE_CHECKING:
    pass

_HEADER_H = 18
_FOOTER_H = 14
_CONTENT_H = DISPLAY_HEIGHT - _HEADER_H - _FOOTER_H


@flint_tool
class PingTool(ShellTool):
    id = "ping"
    icon = chr(0xF4D7)  # fa-route
    tool_yaml = "tools/net/shell_tools/ping.yaml"

    def _build_output_screens(self, stats: PingStats) -> list:
        cards = [
            StatCard(label="AVG",    value=None, color=TEXT_PRIMARY),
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

    def _start_run(self) -> None:
        assert self._param_screen is not None
        argv = self._param_screen.build_argv()

        host = argv[-1] if argv else "?"
        stats = PingStats(host=host)
        parser = PingParser(host=host)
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
                    self._update_cards()
                    if hasattr(self, "_ping_text_screen"):
                        self._ping_text_screen.push_line(line)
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
