from __future__ import annotations

from flint.shell.shell_tool import ShellTool
from pixie.screens.output_screen import OutputScreen
from pixie.screens.rich_output_screen import RichOutputScreen, WidgetLayout, HEADER_H
from pixie.widgets.scrollable_table import ScrollableTable
from pixie.widgets.sparkline import Sparkline
from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.core.tool import flint_tool
from flint.ui.key_hints import HINT_H
from tools.net.shell_tools.mtr_parser import MtrParser, MtrStats

# ADR-0020: tracks RichOutputScreen's own header/footer instead of duplicating
# the literals — these pages are laid out against that screen's chrome.
_HEADER_H = HEADER_H
_FOOTER_H = HINT_H
_CONTENT_H = DISPLAY_HEIGHT - _HEADER_H - _FOOTER_H


@flint_tool
class MtrTool(ShellTool):
    id = "mtr"
    name = "MTR"
    category = "Network"
    icon = ""
    help_text = """\
Network diagnostic combining ping and traceroute.

# Controls
OK      Run
BACK    Exit
"""
    tool_yaml = "tools/net/shell_tools/mtr.yaml"

    def _make_screens(self, stats: MtrStats) -> list:
        rows: list[list[str]] = []
        table = ScrollableTable(
            columns=["HOP", "HOST", "LOSS", "AVG", "JITTER"],
            col_widths=[24, 120, 36, 40, 40],
            rows=rows,
            highlight_last=True,
        )
        table_page = [WidgetLayout(widget=table, rect=(0, _HEADER_H, DISPLAY_WIDTH, _CONTENT_H))]

        spark = Sparkline(samples=[])
        spark_page = [WidgetLayout(widget=spark, rect=(0, _HEADER_H, DISPLAY_WIDTH, _CONTENT_H))]

        text_screen = OutputScreen(self.name, display_parser=self.display_parser)

        rich0 = RichOutputScreen(title=self.name, pages=[table_page])
        rich1 = RichOutputScreen(title=self.name, pages=[spark_page])

        self._mtr_stats = stats
        self._mtr_rows = rows
        self._mtr_table = table
        self._mtr_spark = spark
        self._mtr_text_screen = text_screen

        return [rich0, rich1, text_screen]

    def _make_run_config(self):
        base_argv = self._param_screen.build_argv()
        argv = [base_argv[0]] + ["--raw"] + base_argv[1:]

        target = argv[-1] if argv else "?"
        stats = MtrStats(target=target)
        parser = MtrParser(target=target)
        parser.stats = stats

        screens = self._make_screens(stats)

        def on_line(line: str) -> None:
            parser.feed(line)
            self._update_display()
            if hasattr(self, "_mtr_text_screen"):
                self._mtr_text_screen.push_line(line)

        return argv, screens, on_line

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
