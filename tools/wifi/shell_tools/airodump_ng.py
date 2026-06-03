from __future__ import annotations
import subprocess
import threading

from flint.shell.shell_tool import ShellTool
from flint.ui.screens.output_screen import OutputScreen
from flint.ui.screens.rich_output_screen import RichOutputScreen, WidgetLayout
from flint.ui.widgets.scrollable_table import ScrollableTable
from flint.core.tool import flint_tool
from tools.wifi.shell_tools.airodump_ng_parser import AirodumpParser, AirodumpStats

_HEADER_H = 18
_FOOTER_H = 14
_CONTENT_H = 170 - _HEADER_H - _FOOTER_H


@flint_tool
class AirodumpNgTool(ShellTool):
    id = "airodump_ng"
    name = "Airodump-ng"
    category = "WiFi"
    icon = ""
    tool_yaml = "tools/wifi/shell_tools/airodump_ng.yaml"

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
