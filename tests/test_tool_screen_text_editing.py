"""Regression: ToolScreen.is_text_editing must support tools whose
is_text_editing is inherited from a pixie Screen base (no ctx arg).

This reproduces the CardputerZero crash where opening RF/NFC/GPS/LoRa/IR
Settings and pressing a navigation key raised:

    TypeError: FormScreenBase.is_text_editing() takes 1 positional
               argument but 2 were given

The crash only fired on real hardware because CardputerNavFilter (wired
only for FLINT_TARGET=cardputer) calls is_text_editing() on every nav key.
"""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from flint.core.context import FlintContext
from flint.core.tool import flint_tool
from flint.hal.factory import get_hal
from flint.ui.tool_screen import ToolScreen
from pixie.screens.form_screen_base import FormRow, FormScreenBase


def _make_ctx() -> FlintContext:
    return FlintContext(hal=get_hal())


@flint_tool
class _FormTool(FormScreenBase):
    """A flint tool that reuses a pixie Screen base (like HwSettingsBase)."""

    id = "form_tool_probe"
    name = "Form Probe"
    category = "System"
    icon = None

    def __init__(self) -> None:
        super().__init__("Form Probe", [FormRow("v", "V", "int", 0)], button_label="SAVE")

    def init(self, ctx) -> None:  # noqa: ANN001 - tool contract
        pass

    def deinit(self, ctx) -> None:  # noqa: ANN001 - tool contract
        pass


@flint_tool
class _CtxTool:
    """A flint tool whose is_text_editing follows the ctx-taking contract."""

    id = "ctx_tool_probe"
    name = "Ctx Probe"
    category = "System"
    icon = None

    def init(self, ctx) -> None:  # noqa: ANN001
        pass

    def deinit(self, ctx) -> None:  # noqa: ANN001
        pass

    def render(self, draw, img, theme=None) -> None:  # noqa: ANN001
        pass

    def is_text_editing(self, ctx) -> bool:  # noqa: ANN001
        return True


def test_is_text_editing_screen_base_signature_does_not_raise():
    """Tool inheriting FormScreenBase.is_text_editing(self) must not crash."""
    tool = _FormTool()
    screen = ToolScreen(tool, _make_ctx())
    # Must not raise TypeError; editor is inactive so result is False.
    assert screen.is_text_editing() is False


def test_is_text_editing_ctx_signature_still_supported():
    """Tool whose is_text_editing(self, ctx) takes ctx keeps working."""
    tool = _CtxTool()
    screen = ToolScreen(tool, _make_ctx())
    assert screen.is_text_editing() is True


def test_is_text_editing_absent_returns_false():
    """Tool without is_text_editing reports not editing."""

    @flint_tool
    class _Bare:
        id = "bare_probe"
        name = "Bare"
        category = "System"
        icon = None

        def init(self, ctx) -> None:  # noqa: ANN001
            pass

        def deinit(self, ctx) -> None:  # noqa: ANN001
            pass

        def render(self, draw, img, theme=None) -> None:  # noqa: ANN001
            pass

    screen = ToolScreen(_Bare(), _make_ctx())
    assert screen.is_text_editing() is False
