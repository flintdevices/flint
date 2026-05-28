from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class ArpScanTool(ShellTool):
    id = "arp_scan"
    name = "ARP Scan"
    category = "Network"
    tool_yaml = "tools/net/arp_scan.yaml"
