from __future__ import annotations
import subprocess
import threading

from flint.shell.shell_tool import ShellTool
from flint.ui.screens.output_screen import OutputScreen
from flint.core.tool import flint_tool


@flint_tool
class GatttoolTool(ShellTool):
    id = "gatttool"
    name = "Gatttool"
    category = "Bluetooth"
    icon = ""  # fa-bluetooth
    tool_yaml = "tools/ble/shell_tools/gatttool.yaml"

    def _build_argv(self) -> list[str]:
        assert self._param_screen is not None
        v = self._param_screen.values
        device = str(v.get("device", "")).strip()
        adapter = str(v.get("adapter", "hci0")).strip()
        operation = str(v.get("operation", "primary")).strip()
        handle = str(v.get("handle", "")).strip()
        uuid = str(v.get("uuid", "")).strip()
        value = str(v.get("value", "")).strip()
        sec_level = str(v.get("sec_level", "low")).strip()

        argv = ["gatttool", "-i", adapter, "-b", device, "-l", sec_level, f"--{operation}"]
        if handle:
            argv.extend(["-a", handle])
        if uuid:
            argv.extend(["-u", uuid])
        if value:
            argv.extend(["-n", value])
        return argv

    def _start_run(self) -> None:
        argv = self._build_argv()
        self._output_screens = [OutputScreen(self.name, display_parser=self.display_parser)]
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
                    for screen in self._output_screens:
                        if hasattr(screen, "push_line"):
                            screen.push_line(line)
                self._proc.wait()
                for screen in self._output_screens:
                    if hasattr(screen, "finish"):
                        screen.finish(self._proc.returncode)
            except Exception as e:
                for screen in self._output_screens:
                    if hasattr(screen, "push_line"):
                        screen.push_line(f"error: {e}")
                    if hasattr(screen, "finish"):
                        screen.finish(1)

        self._worker = threading.Thread(target=_run, daemon=True)
        self._worker.start()
