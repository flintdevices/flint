from tools.net.shell_tools.arp_scan import ArpScanTool
from flint.ui.screens.rich_output_screen import RichOutputScreen
from flint.ui.screens.output_screen import OutputScreen
from tools.net.shell_tools.arp_scan_parser import ArpStats


def test_arp_scan_tool_has_rich_screens():
    tool = ArpScanTool()
    stats = ArpStats()
    screens = tool._build_output_screens(stats)
    rich = [s for s in screens if isinstance(s, RichOutputScreen)]
    text = [s for s in screens if isinstance(s, OutputScreen)]
    assert len(rich) == 2
    assert len(text) == 1
