from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class PingTool(ShellTool):
    id = "ping"
    tool_yaml = "tools/net/ping.yaml"
