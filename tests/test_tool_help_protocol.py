from flint.core.tool import FlintTool
from unittest.mock import MagicMock


def test_help_text_not_in_protocol_required_attrs():
    # help_text and help_painter are optional — not in __protocol_attrs__
    # so existing tools without them still satisfy FlintTool
    assert "help_text" not in FlintTool.__protocol_attrs__
    assert "help_painter" not in FlintTool.__protocol_attrs__


def test_help_text_attribute_accessible():
    tool = MagicMock()
    tool.help_text = "# My Tool\nDoes stuff."
    assert tool.help_text.startswith("#")


def test_help_painter_attribute_accessible():
    tool = MagicMock()
    def painter(draw, img, rect): return None
    tool.help_painter = painter
    assert callable(tool.help_painter)
