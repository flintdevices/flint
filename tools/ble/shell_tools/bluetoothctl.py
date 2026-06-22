from __future__ import annotations

from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class BluetoothctlTool(ShellTool):
    id = "bluetoothctl"
    name = "Bluetoothctl"
    category = "Bluetooth"
    icon = ""  # fa-bluetooth
    help_text = """\
# Bluetoothctl
Interactive Bluetooth controller shell.

# Controls
OK      Run
BACK    Exit
"""
    tool_yaml = "tools/ble/shell_tools/bluetoothctl.yaml"

    def _build_argv(self) -> list[str]:
        assert self._param_screen is not None
        v = self._param_screen.values
        command = str(v.get("command", "scan on")).strip()
        extra = str(v.get("extra", "")).strip()
        timeout = int(v.get("timeout", 10))

        argv = ["bluetoothctl", "-t", str(timeout)] + command.split()
        if extra:
            argv.append(extra)
        return argv
