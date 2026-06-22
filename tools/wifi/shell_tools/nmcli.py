from __future__ import annotations

from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class NmcliTool(ShellTool):
    id = "nmcli"
    name = "Nmcli"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi
    help_text = """\
# Nmcli
NetworkManager command-line interface.

# Controls
OK      Run
BACK    Exit
"""
    tool_yaml = "tools/wifi/shell_tools/nmcli.yaml"

    def _build_argv(self) -> list[str]:
        assert self._param_screen is not None
        v = self._param_screen.values
        command = str(v.get("command", "dev wifi list")).strip()
        extra = str(v.get("extra", "")).strip()

        argv = ["nmcli"] + command.split()
        if extra:
            argv += extra.split()
        return argv
