from __future__ import annotations
import threading

from flint.shell.shell_tool import ShellTool
from flint.ui.screens.output_screen import OutputScreen
from flint.core.tool import flint_tool


@flint_tool
class NmcliTool(ShellTool):
    id = "nmcli"
    name = "Nmcli"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi
    tool_yaml = "tools/wifi/shell_tools/nmcli.yaml"

    def _start_run(self) -> None:
        assert self._param_screen is not None
        assert self._ctx is not None
        v = self._param_screen.values
        command = str(v.get("command", "dev wifi list")).strip()
        extra = str(v.get("extra", "")).strip()

        argv = ["nmcli"] + command.split()
        if extra:
            argv += extra.split()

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
