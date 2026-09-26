from __future__ import annotations
from flint.shell.shell_tool import ShellTool
from pixie.screens.output_screen import OutputScreen
from pixie.screens.rich_output_screen import RichOutputScreen, WidgetLayout, HEADER_H
from pixie.widgets.scrollable_table import ScrollableTable
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import (
    SUCCESS,
)
from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.core.tool import flint_tool
from flint.ui.key_hints import HINT_H
from flint.ui.theme import Theme
from tools.net.shell_tools.nmap_parser import NmapParser, NmapStats

# ADR-0020: tracks RichOutputScreen's own header/footer instead of duplicating
# the literals — these pages are laid out against that screen's chrome.
_HEADER_H = HEADER_H
_FOOTER_H = HINT_H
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
        c: ScaledDraw,
        img,
        rect: tuple[int, int, int, int],
    ) -> None:
        _t = Theme()
        x, y, w, h = rect
        s = self._stats
        font_big = _default_font(24)
        font_sm = _default_font(_t.font_size_xs)

        if s.done:
            label = "DONE"
            color = SUCCESS
        elif s.progress_pct is not None:
            label = f"{s.progress_pct:.1f}%"
            color = _t.accent
        else:
            label = "..."
            color = _t.muted

        tw = c.textlength(label, font=font_big)
        c.text((x + (w - tw) // 2, y + h // 2 - 16), label, fill=color, font=font_big)

        hosts_label = f"{s.hosts_up} hosts up"
        tw2 = c.textlength(hosts_label, font=font_sm)
        c.text((x + (w - tw2) // 2, y + h // 2 + 16), hosts_label, fill=_t.muted, font=font_sm)

        if s.elapsed:
            elapsed_label = f"{s.elapsed}s elapsed"
            tw3 = c.textlength(elapsed_label, font=font_sm)
            c.text((x + (w - tw3) // 2, y + h // 2 + 28), elapsed_label, fill=_t.muted, font=font_sm)


@flint_tool
class NmapTool(ShellTool):
    id = "nmap"
    icon = ""
    help_text = """\
Network mapper and port scanner.

# Controls
OK      Run scan
BACK    Exit
"""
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

    def _make_screens(self, stats: NmapStats) -> list:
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

    def _make_run_config(self):
        argv = self._build_nmap_argv()

        stats = NmapStats()
        parser = NmapParser()
        parser.stats = stats

        screens = self._make_screens(stats)

        def on_line(line: str) -> None:
            parser.feed(line)
            self._update_display()
            if hasattr(self, "_nmap_text_screen"):
                self._nmap_text_screen.push_line(line)

        return argv, screens, on_line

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
