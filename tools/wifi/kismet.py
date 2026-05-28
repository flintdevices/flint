from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class KismetTool(ShellTool):
    id = "kismet"
    name = "Kismet"
    category = "WiFi"
    icon = ""  # fa-wifi
    tool_yaml = "tools/wifi/kismet.yaml"
