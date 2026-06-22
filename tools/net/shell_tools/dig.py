from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class DigTool(ShellTool):
    id = "dig"
    name = "Dig"
    category = "Network"
    icon = chr(0xF0AC)  # fa-globe
    help_text = """\
# Dig
DNS lookup utility.

# Controls
OK      Run
BACK    Exit
"""
    tool_yaml = "tools/net/shell_tools/dig.yaml"
