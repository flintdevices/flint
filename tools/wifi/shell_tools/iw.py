from __future__ import annotations

from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class IwTool(ShellTool):
    id = "iw"
    name = "Iw"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi
    help_text = """\
# iw
nl80211-based wireless interface configuration tool.

# Controls
OK      Run
BACK    Exit
"""
    tool_yaml = "tools/wifi/shell_tools/iw.yaml"

    def _build_argv(self) -> list[str]:
        assert self._param_screen is not None
        v = self._param_screen.values
        interface = str(v.get("interface", "wlan0")).strip()
        command = str(v.get("command", "scan")).strip()
        return ["iw", "dev", interface] + command.split()
