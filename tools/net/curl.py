from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class CurlTool(ShellTool):
    id = "curl"
    name = "Curl"
    category = "Network"
    icon = ""  # fa-globe
    tool_yaml = "tools/net/curl.yaml"
