from __future__ import annotations

import random
import threading
import time
from typing import TYPE_CHECKING

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.display.theme import (
    VOID, BG_PRIMARY, BG_SECONDARY, STONE_700, STONE_600,
    TEXT_PRIMARY, TEXT_MUTED, TEXT_ACCENT,
    CYAN_500, SUCCESS, WARNING, ERROR,
    load_font,
)
from flint.ui.key_hints import render_key_hints

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_HEADER_H = 18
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
    name = "Snake"
    category = "Games"
    icon = chr(0xF11B)  # fa-gamepad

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

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        from flint.ui.theme import Theme
        _t = theme or Theme()
        w, h = img.width, img.height
        font_sm = load_font("sm")
        font_xs = load_font("xs")

        draw.rectangle([(0, 0), (w, h)], fill=VOID)

        # Header
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
        draw.text((_PAD_X, 3), "SNAKE", font=font_sm, fill=TEXT_ACCENT)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700, width=1)

        with self._lock:
            snake = list(self._snake)
            food = self._food
            score = self._score
            game_over = self._game_over

        # Board background
        bx1 = _BOARD_X
        by1 = _BOARD_Y
        bx2 = bx1 + _BOARD_PX_W
        by2 = by1 + _BOARD_PX_H
        draw.rectangle([(bx1, by1), (bx2, by2)], fill=BG_PRIMARY, outline=STONE_600)

        # Snake segments
        for i, (gx, gy) in enumerate(snake):
            px = bx1 + gx * _CELL
            py = by1 + gy * _CELL
            color = CYAN_500 if i == 0 else TEXT_ACCENT
            draw.rectangle([(px + 1, py + 1), (px + _CELL - 1, py + _CELL - 1)], fill=color)

        # Food
        fx = bx1 + food[0] * _CELL
        fy = by1 + food[1] * _CELL
        draw.rectangle([(fx + 1, fy + 1), (fx + _CELL - 1, fy + _CELL - 1)], fill=SUCCESS)

        # Side panel (right of board)
        panel_x = bx2 + 8
        py = _BOARD_Y + 4
        draw.text((panel_x, py), "SCORE", font=font_xs, fill=TEXT_MUTED)
        py += 12
        draw.text((panel_x, py), str(score), font=font_sm, fill=TEXT_PRIMARY)
        py += 20
        draw.line([(panel_x, py), (w - _PAD_X, py)], fill=STONE_700, width=1)
        py += 4
        draw.text((panel_x, py), "▲▼◄ ►", font=font_xs, fill=TEXT_MUTED)
        py += 12
        draw.text((panel_x, py), "Move", font=font_xs, fill=TEXT_MUTED)
        py += 14
        draw.text((panel_x, py), "OK", font=font_xs, fill=TEXT_MUTED)
        py += 12
        draw.text((panel_x, py), "Restart", font=font_xs, fill=TEXT_MUTED)

        if game_over:
            # Overlay banner
            ov_x1 = bx1 + 8
            ov_y1 = by1 + _BOARD_PX_H // 2 - 16
            ov_x2 = bx2 - 8
            ov_y2 = ov_y1 + 32
            draw.rectangle([(ov_x1, ov_y1), (ov_x2, ov_y2)], fill=BG_SECONDARY)
            draw.rectangle([(ov_x1, ov_y1), (ov_x2, ov_y2)], outline=ERROR)
            draw.text((ov_x1 + 20, ov_y1 + 4), "GAME OVER", font=font_sm, fill=ERROR)
            draw.text((ov_x1 + 14, ov_y1 + 18), "OK to restart", font=font_xs, fill=WARNING)

        render_key_hints(draw, img, hints=[("▲▼◄ ►", "Move"), ("OK", "Restart"), ("BACK", "Exit")])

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
