import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from unittest.mock import MagicMock, call
from PIL import Image
from flint.core.context import FlintContext
from flint.hal.factory import get_hal
from flint.core.registry import Registry
from flint.shell.shell import Shell, ShellState


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal(), tool_id="")


@pytest.fixture
def registry():
    reg = Registry()
    reg.discover("tools")
    return reg


@pytest.fixture
def shell(ctx, registry):
    return Shell(ctx, registry)


def test_initial_state_is_menu(shell):
    assert shell.state == ShellState.MENU


def test_select_tool_transitions_to_tool(shell, registry):
    tools = registry.all()
    assert len(tools) > 0
    shell.select_tool(tools[0].id)
    assert shell.state == ShellState.TOOL
    assert shell.active_tool is not None


def test_back_from_tool_returns_to_menu(shell, registry):
    tools = registry.all()
    shell.select_tool(tools[0].id)
    shell.back()
    assert shell.state == ShellState.MENU
    assert shell.active_tool is None


def test_deinit_called_on_back(shell, registry, ctx):
    tools = registry.all()
    tool = tools[0]
    original_deinit = tool.deinit
    deinit_calls = []
    tool.deinit = lambda c: deinit_calls.append(c)
    shell.select_tool(tool.id)
    shell.back()
    assert len(deinit_calls) == 1
    tool.deinit = original_deinit


def test_deinit_called_on_exit(shell, registry, ctx):
    tools = registry.all()
    tool = tools[0]
    deinit_calls = []
    original_deinit = tool.deinit
    tool.deinit = lambda c: deinit_calls.append(c)
    shell.select_tool(tool.id)
    shell.exit()
    assert len(deinit_calls) == 1
    tool.deinit = original_deinit


def test_render_returns_image(shell):
    img = shell.render()
    assert isinstance(img, Image.Image)
    assert img.size == (320, 170)
