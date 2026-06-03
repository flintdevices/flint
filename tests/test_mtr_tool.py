from tools.net.shell_tools.mtr import MtrTool


def test_mtr_tool_has_rich_ui_screens():
    from tools.net.shell_tools.mtr_parser import MtrStats
    tool = MtrTool()
    stats = MtrStats(target="8.8.8.8")
    screens = tool._build_output_screens(stats)
    from flint.ui.screens.rich_output_screen import RichOutputScreen
    from flint.ui.screens.output_screen import OutputScreen
    rich_screens = [s for s in screens if isinstance(s, RichOutputScreen)]
    text_screens = [s for s in screens if isinstance(s, OutputScreen)]
    assert len(rich_screens) == 2
    assert len(text_screens) == 1
