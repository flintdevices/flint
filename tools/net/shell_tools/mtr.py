from __future__ import annotations
import subprocess
import threading

from flint.shell.shell_tool import ShellTool
from flint.ui.screens.output_screen import OutputScreen
from flint.ui.screens.rich_output_screen import RichOutputScreen, WidgetLayout
from flint.ui.widgets.scrollable_table import ScrollableTable
from flint.ui.widgets.sparkline import Sparkline
from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.core.tool import flint_tool
from tools.net.shell_tools.mtr_parser import MtrParser, MtrStats

_HEADER_H = 18
_FOOTER_H = 14
_CONTENT_H = DISPLAY_HEIGHT - _HEADER_H - _FOOTER_H


@flint_tool
class MtrTool(ShellTool):
    id = "mtr"
    name = "MTR"
    category = "Network"
    icon = ""
    tool_yaml = "tools/net/shell_tools/mtr.yaml"

    def _build_output_screens(self, stats: MtrStats) -> list:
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
