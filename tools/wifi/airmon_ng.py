from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class AirmonNgTool(ShellTool):
    id = "airmon_ng"
    name = "Airmon-ng"
    category = "Wifi"
    tool_yaml = "tools/wifi/airmon_ng.yaml"
