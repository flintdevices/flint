from __future__ import annotations
import threading

from flint.shell.shell_tool import ShellTool
from flint.ui.screens.output_screen import OutputScreen
from flint.core.tool import flint_tool


@flint_tool
class AirmonNgTool(ShellTool):
    id = "airmon_ng"
    name = "Airmon-ng"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi
    tool_yaml = "tools/wifi/shell_tools/airmon_ng.yaml"

    def _start_run(self) -> None:
        assert self._param_screen is not None
        assert self._ctx is not None
        v = self._param_screen.values
        action = str(v.get("action", "start")).strip()
        interface = str(v.get("interface", "")).strip()
        channel = int(v.get("channel", 0))

        argv = ["airmon-ng"] + action.split()
        if interface:
            argv.append(interface)
        if channel > 0:
            argv.append(str(channel))

        self._output_screens = [OutputScreen(self.name, display_parser=self.display_parser)]
        self._screen_idx = 0
        self._active = "OUTPUT"
        self._killed = False

        def _run() -> None:
            screens = self._output_screens

            def on_line(line: str) -> None:
                for screen in screens:
                    if hasattr(screen, "push_line"):
                        screen.push_line(line)

            try:
                rc = self._ctx.hal.sys_spawn(argv, on_line, lambda: self._killed)  # type: ignore[union-attr]
                for screen in screens:
                    if hasattr(screen, "finish"):
                        screen.finish(rc)
            except Exception as e:
                for screen in screens:
                    if hasattr(screen, "push_line"):
                        screen.push_line(f"error: {e}")
                    if hasattr(screen, "finish"):
                        screen.finish(1)

        self._worker = threading.Thread(target=_run, daemon=True)
        self._worker.start()
