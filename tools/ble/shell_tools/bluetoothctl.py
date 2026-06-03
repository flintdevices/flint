from __future__ import annotations
import subprocess
import threading

from flint.shell.shell_tool import ShellTool
from flint.ui.screens.output_screen import OutputScreen
from flint.core.tool import flint_tool


@flint_tool
class BluetoothctlTool(ShellTool):
    id = "bluetoothctl"
    name = "Bluetoothctl"
    category = "Bluetooth"
    icon = ""  # fa-bluetooth
    tool_yaml = "tools/ble/shell_tools/bluetoothctl.yaml"

    def _start_run(self) -> None:
        assert self._param_screen is not None
        v = self._param_screen.values
        command = str(v.get("command", "scan on")).strip()
        extra = str(v.get("extra", "")).strip()
        timeout = int(v.get("timeout", 10))

        argv = ["bluetoothctl", "-t", str(timeout)] + command.split()
        if extra:
            argv.append(extra)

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
