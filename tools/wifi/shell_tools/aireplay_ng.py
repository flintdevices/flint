from __future__ import annotations

from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool

_ATTACK_FLAGS: dict[str, str] = {
    "deauth":          "-0",
    "fake_auth":       "-1",
    "arp_replay":      "-3",
    "injection_test":  "-9",
}


@flint_tool
class AireplayNgTool(ShellTool):
    id = "aireplay_ng"
    name = "Aireplay-ng"
    category = "WiFi"
    icon = chr(0xF0E7)  # fa-bolt
    help_text = """\
# Aireplay-ng
Packet injection tool for 802.11 attacks.

# Controls
OK      Run
BACK    Exit
"""
    tool_yaml = "tools/wifi/shell_tools/aireplay_ng.yaml"

    def _build_argv(self) -> list[str]:
        assert self._param_screen is not None
        v = self._param_screen.values
        attack = str(v.get("attack", "deauth"))
        interface = str(v.get("interface", "wlan0mon")).strip()
        bssid = str(v.get("bssid", "")).strip()
        client = str(v.get("client", "")).strip()
        count = int(v.get("count", 10))

        flag = _ATTACK_FLAGS.get(attack, "-0")
        argv = ["aireplay-ng", flag, str(count)]
        if bssid:
            argv.extend(["-a", bssid])
        if client:
            argv.extend(["-c", client])
        argv.append(interface)
        return argv

