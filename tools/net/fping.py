from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class FpingTool(ShellTool):
    id = "fping"
    name = "Fping"
    category = "Network"
    tool_yaml = "tools/net/fping.yaml"
