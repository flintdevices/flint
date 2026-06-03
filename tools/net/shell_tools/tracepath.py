from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class TracepathTool(ShellTool):
    id = "tracepath"
    name = "Tracepath"
    category = "Network"
    icon = chr(0xF4D7)  # fa-route
    tool_yaml = "tools/net/shell_tools/tracepath.yaml"
