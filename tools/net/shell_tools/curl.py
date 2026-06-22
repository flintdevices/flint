from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class CurlTool(ShellTool):
    id = "curl"
    name = "Curl"
    category = "Network"
    icon = chr(0xF0AC)  # fa-globe
    help_text = """\
# cURL
HTTP/HTTPS request tool.

# Controls
OK      Run
BACK    Exit
"""
    tool_yaml = "tools/net/shell_tools/curl.yaml"
