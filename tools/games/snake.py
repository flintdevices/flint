from __future__ import annotations

import random
import threading
import time
from typing import TYPE_CHECKING


from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import (
    SUCCESS, ERROR,
)
from flint.ui.key_hints import render_key_hints
from flint.ui.primitives import draw_banner, draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from pixie.widgets.canvas import Canvas

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_HEADER_H = HEADER_H
_PAD_X = 4
_PAD_Y = 2

# Game grid: 20×16 cells at 8px each = 160×128 px (fits left side of 320×170)
_CELL = 8
_GRID_W = 20
_GRID_H = 16
_BOARD_X = _PAD_X
_BOARD_Y = _HEADER_H + _PAD_Y
_BOARD_PX_W = _GRID_W * _CELL   # 160
_BOARD_PX_H = _GRID_H * _CELL   # 128

_TICK = 0.13   # seconds per frame (~7.5 FPS)

_DIR_DELTAS = {
    "UP":    (0, -1),
    "DOWN":  (0,  1),
    "LEFT":  (-1, 0),
    "RIGHT": (1,  0),
}


def _opposite(d1: tuple[int, int], d2: tuple[int, int]) -> bool:
    return d1[0] == -d2[0] and d1[1] == -d2[1]


def _random_empty(snake: list[tuple[int, int]]) -> tuple[int, int]:
    occupied = set(snake)
    while True:
        pos = (random.randint(0, _GRID_W - 1), random.randint(0, _GRID_H - 1))
        if pos not in occupied:
            return pos


@flint_tool
class SnakeTool:
    id = "snake"
    name = N_("Snake")
    category = N_("Games")
    icon = chr(0xF11B)  # fa-gamepad
    help_text = N_("""\
Classic Snake game.

# Controls
UP / DOWN / LEFT / RIGHT   Steer
OK                         Pause / resume
ESC                        Exit
""")

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = False
        self._snake: list[tuple[int, int]] = []
        self._direction = (1, 0)
        self._next_dir = (1, 0)
        self._food: tuple[int, int] = (0, 0)
        self._score = 0
        self._game_over = False

    def _reset(self) -> None:
        cx, cy = _GRID_W // 2, _GRID_H // 2
        self._snake = [(cx, cy), (cx - 1, cy), (cx - 2, cy)]
        self._direction = (1, 0)
        self._next_dir = (1, 0)
        self._food = _random_empty(self._snake)
        self._score = 0
        self._game_over = False

    def init(self, ctx: FlintContext) -> None:
        self._stop = False
        self._reset()
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self) -> None:
        while not self._stop:
            t0 = time.monotonic()
            with self._lock:
                if not self._game_over:
                    self._step()
            elapsed = time.monotonic() - t0
            sleep = max(0.0, _TICK - elapsed)
            # Poll stop flag in small increments so deinit is responsive
            deadline = time.monotonic() + sleep
            while not self._stop and time.monotonic() < deadline:
                time.sleep(0.02)

    def _step(self) -> None:
        self._direction = self._next_dir
        hx, hy = self._snake[0]
        dx, dy = self._direction
        new_head = (hx + dx, hy + dy)

        # Wall or self collision → game over
        if (new_head[0] < 0 or new_head[0] >= _GRID_W or
                new_head[1] < 0 or new_head[1] >= _GRID_H or
                new_head in self._snake):
            self._game_over = True
            return

        self._snake.insert(0, new_head)
        if new_head == self._food:
            self._score += 1
            self._food = _random_empty(self._snake)
        else:
            self._snake.pop()

    def deinit(self, ctx: FlintContext) -> None:
        self._stop = True

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        draw_tool_header(c, img, tr("SNAKE"), title_color=_t.accent, bg_color=_t.status_bg)

        with self._lock:
            snake = list(self._snake)
            food = self._food
            score = self._score
            game_over = self._game_over

        board_rect = (_BOARD_X, _BOARD_Y, _BOARD_PX_W, _BOARD_PX_H)
        Canvas(painter=lambda draw, img, rect: self._paint_board(
            draw, rect, snake, food, game_over, _t
        )).render(c, img, board_rect)

        panel_x = _BOARD_X + _BOARD_PX_W + 8
        panel_rect = (panel_x, _BOARD_Y, w - panel_x - _PAD_X, _BOARD_PX_H)
        Canvas(painter=lambda draw, img, rect: self._paint_panel(
            draw, rect, score, game_over, _t
        )).render(c, img, panel_rect)

        render_key_hints(c, img, hints=[("▲▼◄ ►", tr("Move")), ("OK", tr("Restart")), ("ESC", tr("Exit"))], text_color=_t.muted)

    def _paint_board(self, c, rect, snake, food, game_over, _t) -> None:
        x, y, w, h = rect
        c.rectangle([(0, 0), (w - 1, h - 1)], fill=_t.status_bg, outline=_t.muted)

        for i, (gx, gy) in enumerate(snake):
            color = _t.accent if i == 0 else _t.fg
            px = gx * _CELL
            py = gy * _CELL
            c.rectangle([(px + 1, py + 1), (px + _CELL - 1, py + _CELL - 1)], fill=color)

        fx = food[0] * _CELL
        fy = food[1] * _CELL
        c.rectangle([(fx + 1, fy + 1), (fx + _CELL - 1, fy + _CELL - 1)], fill=SUCCESS)

        if game_over:
            ov_x1 = 8
            ov_y1 = h // 2 - 16
            ov_x2 = w - 8
            draw_banner(c, (ov_x1, ov_y1, ov_x2, ov_y1 + 32), tr("GAME OVER"), tr("OK to restart"), ERROR)

    def _paint_panel(self, c, rect, score, game_over, _t) -> None:
        font_xs = _default_font(_t.font_size_xs)
        font_sm = _default_font(_t.font_size_sm)
        x, y, w, h = rect
        py = 4
        c.text((0, py), tr("SCORE"), font=font_xs, fill=_t.muted)
        py += 12
        c.text((0, py), str(score), font=font_sm, fill=_t.fg)
        py += 20
        c.line([(0, py), (w, py)], fill=_t.muted, width=1)
        py += 4
        c.text((0, py), "▲▼◄ ►", font=font_xs, fill=_t.muted)
        py += 12
        c.text((0, py), tr("Move"), font=font_xs, fill=_t.muted)
        py += 14
        c.text((0, py), "OK", font=font_xs, fill=_t.muted)
        py += 12
        c.text((0, py), tr("Restart"), font=font_xs, fill=_t.muted)

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        if key == "OK":
            with self._lock:
                if self._game_over:
                    self._reset()
            return None
        delta = _DIR_DELTAS.get(key)
        if delta:
            with self._lock:
                if not _opposite(delta, self._direction):
                    self._next_dir = delta
        return None
