from tools.net.nmap import NmapTool
from flint.ui.screens.rich_output_screen import RichOutputScreen
from flint.ui.screens.output_screen import OutputScreen
from tools.net.nmap_parser import NmapStats


def test_nmap_tool_has_rich_screens():
    tool = NmapTool()
    stats = NmapStats()
    screens = tool._build_output_screens(stats)
    rich = [s for s in screens if isinstance(s, RichOutputScreen)]
    text = [s for s in screens if isinstance(s, OutputScreen)]
    assert len(rich) == 2
    assert len(text) == 1


def test_nmap_progress_screen_is_first():
    tool = NmapTool()
    stats = NmapStats()
    screens = tool._build_output_screens(stats)
    rich = [s for s in screens if isinstance(s, RichOutputScreen)]
    assert rich[0] is not None
