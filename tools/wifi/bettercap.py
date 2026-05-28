from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class BettercapTool(ShellTool):
    id = "bettercap"
    name = "Bettercap"
    category = "Wifi"
    tool_yaml = "tools/wifi/bettercap.yaml"
