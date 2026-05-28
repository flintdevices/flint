from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class TracerouteTool(ShellTool):
    id = "traceroute"
    tool_yaml = "tools/net/traceroute.yaml"
