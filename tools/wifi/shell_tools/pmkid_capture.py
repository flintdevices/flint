from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool

_NOISE_PREFIXES = ("info:", "warning: already")


@flint_tool
class PMKIDCaptureTool(ShellTool):
    id = "pmkid_capture"
    name = "PMKID Capture"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi
    help_text = """\
# PMKID Capture
Captures PMKID hashes from WPA2 APs without requiring a client.

# Controls
OK      Start / stop
BACK    Exit
"""
    tool_yaml = "tools/wifi/shell_tools/pmkid_capture.yaml"

    def display_parser(self, line: str) -> str | None:
        if not line.strip():
            return None
        lower = line.lower()
        if any(lower.startswith(p) for p in _NOISE_PREFIXES):
            return None
        return line
