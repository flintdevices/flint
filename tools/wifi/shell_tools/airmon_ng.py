from __future__ import annotations

from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class AirmonNgTool(ShellTool):
    id = "airmon_ng"
    name = "Airmon-ng"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi
    help_text = """\
# Airmon-ng
Enable or disable monitor mode on a wireless interface.

# Controls
OK      Run
BACK    Exit
"""
    tool_yaml = "tools/wifi/shell_tools/airmon_ng.yaml"

    def _build_argv(self) -> list[str]:
        assert self._param_screen is not None
        v = self._param_screen.values
        action = str(v.get("action", "start")).strip()
        interface = str(v.get("interface", "")).strip()
        channel = int(v.get("channel", 0))

        argv = ["airmon-ng"] + action.split()
        if interface:
            argv.append(interface)
        if channel > 0:
            argv.append(str(channel))
        return argv
