from tools.wifi.shell_tools.airodump_ng import AirodumpNgTool
from flint.ui.screens.rich_output_screen import RichOutputScreen
from flint.ui.screens.output_screen import OutputScreen
from tools.wifi.shell_tools.airodump_ng_parser import AirodumpStats


def test_airodump_tool_has_rich_screens():
    tool = AirodumpNgTool()
    stats = AirodumpStats()
    screens = tool._build_output_screens(stats)
    rich = [s for s in screens if isinstance(s, RichOutputScreen)]
    text = [s for s in screens if isinstance(s, OutputScreen)]
    assert len(rich) == 2
    assert len(text) == 1
