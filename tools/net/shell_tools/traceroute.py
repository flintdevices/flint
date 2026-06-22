from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class TracerouteTool(ShellTool):
    id = "traceroute"
    name = "Traceroute"
    category = "Network"
    icon = chr(0xF4D7)  # fa-route
    help_text = """\
# Traceroute
Trace the network route to a destination host.

# Controls
OK      Run
BACK    Exit
"""
    tool_yaml = "tools/net/shell_tools/traceroute.yaml"

    def display_parser(self, line: str) -> str | None:
        # Skip the header line ("traceroute to ...")
        if line.startswith("traceroute to"):
            return None
        return line
