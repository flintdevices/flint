from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class TracepathTool(ShellTool):
    id = "tracepath"
    name = "Tracepath"
    category = "Network"
    tool_yaml = "tools/net/tracepath.yaml"
