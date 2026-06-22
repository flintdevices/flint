from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class WgetTool(ShellTool):
    id = "wget"
    name = "Wget"
    category = "Network"
    icon = chr(0xF0AC)  # fa-globe
    help_text = """\
# Wget
Non-interactive HTTP/FTP downloader.

# Controls
OK      Download
BACK    Exit
"""
    tool_yaml = "tools/net/shell_tools/wget.yaml"
