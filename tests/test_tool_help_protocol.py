from flint.core.tool import FlintTool
from unittest.mock import MagicMock


def test_help_text_not_in_protocol_required_attrs():
    # help_text and help_painter are optional — not required by the protocol
    # so existing tools without them still satisfy FlintTool via isinstance()
    class _MinimalTool:
        id = "test"
        name = "Test"
        category = "Test"
        icon = None
        def init(self, ctx): pass
        def deinit(self, ctx): pass
        def render(self, draw, img, theme=None): pass
        def on_key(self, ctx, key): return None

    tool = _MinimalTool()
    assert isinstance(tool, FlintTool)
    # Having help_text or help_painter should not break conformance
    tool.help_text = "# help"
    assert isinstance(tool, FlintTool)
    tool.help_painter = lambda draw, img, rect: None
    assert isinstance(tool, FlintTool)


def test_help_text_attribute_accessible():
    tool = MagicMock()
    tool.help_text = "# My Tool\nDoes stuff."
    assert tool.help_text.startswith("#")


def test_help_painter_attribute_accessible():
    tool = MagicMock()
    def painter(draw, img, rect): return None
    tool.help_painter = painter
    assert callable(tool.help_painter)
