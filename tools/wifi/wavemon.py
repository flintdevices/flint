from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class WavemonTool(ShellTool):
    id = "wavemon"
    name = "Wavemon"
    category = "Wifi"
    tool_yaml = "tools/wifi/wavemon.yaml"
