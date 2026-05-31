import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


# ---------------------------------------------------------------------------
# Snake
# ---------------------------------------------------------------------------

@pytest.fixture
def snake_tool():
    from tools.games.snake import SnakeTool
    return SnakeTool()


def test_snake_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("snake")
    assert tool is not None
    assert tool.name
    assert tool.category == "Games"


def test_snake_init_returns_under_16ms(snake_tool, ctx):
    start = time.perf_counter()
    snake_tool.init(ctx)
    elapsed = time.perf_counter() - start
    snake_tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed*1000:.1f}ms"


def test_snake_deinit_idempotent(snake_tool, ctx):
    snake_tool.init(ctx)
    snake_tool.deinit(ctx)
    snake_tool.deinit(ctx)


def test_snake_render_does_not_raise(snake_tool, ctx):
    snake_tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    snake_tool.render(draw, img)
    snake_tool.deinit(ctx)


def test_snake_render_with_theme_does_not_raise(snake_tool, ctx):
    from flint.ui.theme import Theme
    snake_tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    snake_tool.render(draw, img, theme=Theme())
    snake_tool.deinit(ctx)


def test_snake_on_key_does_not_raise(snake_tool, ctx):
    snake_tool.init(ctx)
    for key in ("UP", "DOWN", "LEFT", "RIGHT", "OK", "BACK"):
        snake_tool.on_key(ctx, key)
    snake_tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Pong
# ---------------------------------------------------------------------------

@pytest.fixture
def pong_tool():
    from tools.games.pong import PongTool
    return PongTool()


def test_pong_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("pong")
    assert tool is not None
    assert tool.name
    assert tool.category == "Games"


def test_pong_init_returns_under_16ms(pong_tool, ctx):
    start = time.perf_counter()
    pong_tool.init(ctx)
    elapsed = time.perf_counter() - start
    pong_tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed*1000:.1f}ms"


def test_pong_deinit_idempotent(pong_tool, ctx):
    pong_tool.init(ctx)
    pong_tool.deinit(ctx)
    pong_tool.deinit(ctx)


def test_pong_render_does_not_raise(pong_tool, ctx):
    pong_tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    pong_tool.render(draw, img)
    pong_tool.deinit(ctx)


def test_pong_render_with_theme_does_not_raise(pong_tool, ctx):
    from flint.ui.theme import Theme
    pong_tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    pong_tool.render(draw, img, theme=Theme())
    pong_tool.deinit(ctx)


def test_pong_on_key_does_not_raise(pong_tool, ctx):
    pong_tool.init(ctx)
    for key in ("UP", "DOWN", "OK", "KEY1", "BACK"):
        pong_tool.on_key(ctx, key)
    pong_tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Tetris
# ---------------------------------------------------------------------------

@pytest.fixture
def tetris_tool():
    from tools.games.tetris import TetrisTool
    return TetrisTool()


def test_tetris_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("tetris")
    assert tool is not None
    assert tool.name
    assert tool.category == "Games"


def test_tetris_init_returns_under_16ms(tetris_tool, ctx):
    start = time.perf_counter()
    tetris_tool.init(ctx)
    elapsed = time.perf_counter() - start
    tetris_tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed*1000:.1f}ms"


def test_tetris_deinit_idempotent(tetris_tool, ctx):
    tetris_tool.init(ctx)
    tetris_tool.deinit(ctx)
    tetris_tool.deinit(ctx)


def test_tetris_render_does_not_raise(tetris_tool, ctx):
    tetris_tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tetris_tool.render(draw, img)
    tetris_tool.deinit(ctx)


def test_tetris_render_with_theme_does_not_raise(tetris_tool, ctx):
    from flint.ui.theme import Theme
    tetris_tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tetris_tool.render(draw, img, theme=Theme())
    tetris_tool.deinit(ctx)


def test_tetris_on_key_does_not_raise(tetris_tool, ctx):
    tetris_tool.init(ctx)
    for key in ("LEFT", "RIGHT", "UP", "DOWN", "KEY1", "BACK"):
        tetris_tool.on_key(ctx, key)
    tetris_tool.deinit(ctx)
