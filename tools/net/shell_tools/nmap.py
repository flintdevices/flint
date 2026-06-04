from __future__ import annotations
import subprocess
import threading
from typing import TYPE_CHECKING

from flint.shell.shell_tool import ShellTool
from flint.ui.screens.output_screen import OutputScreen
from flint.ui.screens.rich_output_screen import RichOutputScreen, WidgetLayout
from flint.ui.widgets.scrollable_table import ScrollableTable
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import (
    TEXT_MUTED, TEXT_ACCENT, SUCCESS, TEXT_SIZE,
)
from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.core.tool import flint_tool
from tools.net.shell_tools.nmap_parser import NmapParser, NmapStats

if TYPE_CHECKING:
    from PIL import Image

_HEADER_H = 18
_FOOTER_H = 14
_CONTENT_H = DISPLAY_HEIGHT - _HEADER_H - _FOOTER_H

_SCAN_FLAGS: dict[str, list[str]] = {
    "ping":    ["-sn"],
    "quick":   ["-F"],
    "service": ["-sV"],
}


class _ProgressWidget:
    def __init__(self, stats: NmapStats) -> None:
        self._stats = stats

    def render(
        self,
        draw: ScaledDraw,
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        s = self._stats
        font_big = _default_font(TEXT_SIZE["2xl"])
        font_sm = _default_font(TEXT_SIZE["xs"])

        if s.done:
            label = "DONE"
            color = SUCCESS
        elif s.progress_pct is not None:
            label = f"{s.progress_pct:.1f}%"
            color = TEXT_ACCENT
        else:
            label = "..."
            color = TEXT_MUTED

        tw = draw.textlength(label, font=font_big)
        draw.text((x + (w - tw) // 2, y + h // 2 - 16), label, fill=color, font=font_big)

        hosts_label = f"{s.hosts_up} hosts up"
        tw2 = draw.textlength(hosts_label, font=font_sm)
        draw.text((x + (w - tw2) // 2, y + h // 2 + 16), hosts_label, fill=TEXT_MUTED, font=font_sm)

        if s.elapsed:
            elapsed_label = f"{s.elapsed}s elapsed"
            tw3 = draw.textlength(elapsed_label, font=font_sm)
            draw.text((x + (w - tw3) // 2, y + h // 2 + 28), elapsed_label, fill=TEXT_MUTED, font=font_sm)


@flint_tool
class NmapTool(ShellTool):
    id = "nmap"
    icon = ""
    tool_yaml = "tools/net/shell_tools/nmap.yaml"

    def _build_nmap_argv(self) -> list[str]:
        assert self._param_screen is not None
        v = self._param_screen.values

        target = str(v.get("target", "")).strip()
        timing = int(v.get("timing", 4))
        scan_type = str(v.get("scan_type", "ping"))
        ports = str(v.get("ports", "")).strip().replace(" ", "")
        no_ping = bool(v.get("no_ping", False))

        argv = ["nmap", f"-T{timing}"]
        argv.extend(_SCAN_FLAGS.get(scan_type, []))
        if no_ping:
            argv.append("-Pn")
        if ports:
            argv.extend(["-p", ports])
        argv.append(target)
        return argv

    def _build_output_screens(self, stats: NmapStats) -> list:
        progress_widget = _ProgressWidget(stats)
        progress_page = [WidgetLayout(widget=progress_widget, rect=(0, _HEADER_H, DISPLAY_WIDTH, _CONTENT_H))]

        host_rows: list[list[str]] = []
        host_table = ScrollableTable(
            columns=["HOST", "PORT", "SVC", "ST"],
            col_widths=[140, 50, 80, 30],
            rows=host_rows,
        )
        host_page = [WidgetLayout(widget=host_table, rect=(0, _HEADER_H, DISPLAY_WIDTH, _CONTENT_H))]

        text_screen = OutputScreen(self.name, display_parser=self.display_parser)

        rich0 = RichOutputScreen(title=self.name, pages=[progress_page])
        rich1 = RichOutputScreen(title=self.name, pages=[host_page])

        self._nmap_stats = stats
        self._nmap_host_rows = host_rows
        self._nmap_text_screen = text_screen

        return [rich0, rich1, text_screen]

    def _start_run(self) -> None:
        argv = self._build_nmap_argv()

        stats = NmapStats()
        parser = NmapParser()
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
                    if hasattr(self, "_nmap_text_screen"):
                        self._nmap_text_screen.push_line(line)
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
        if not hasattr(self, "_nmap_stats"):
            return
        s = self._nmap_stats
        new_rows: list[list[str]] = []
        for host in s.hosts:
            label = host.hostname if host.hostname != host.ip else host.ip
            if host.ports:
                for port in host.ports:
                    if port.state == "open":
                        new_rows.append([label[:18], str(port.port), port.service[:10], port.state[:6]])
                        label = ""
            else:
                new_rows.append([label[:18], "--", "--", "--"])
        # Atomic replacement avoids render iterating a partially-cleared list
        if hasattr(self, "_nmap_host_rows"):
            self._nmap_host_rows[:] = new_rows
