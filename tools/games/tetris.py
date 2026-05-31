from __future__ import annotations

import random
import threading
import time
from typing import TYPE_CHECKING

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.display.theme import (
    VOID, BG_PRIMARY, BG_SECONDARY, STONE_700, STONE_600, STONE_800,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_ACCENT,
    CYAN_500, CYAN_600, SUCCESS, WARNING, ERROR, INFO,
    load_font,
)
from flint.ui.key_hints import render_key_hints

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_HEADER_H = 18
_PAD_X = 4
_PAD_Y = 2

_BOARD_W = 10
_BOARD_H = 20
_CELL = 6
_OX = _PAD_X + 2          # board origin X (px)
_OY = _HEADER_H + _PAD_Y  # board origin Y (px)
_PANEL_X = _OX + _BOARD_W * _CELL + 6   # right side panel start

# Tetrominoes: shape matrices and theme-token colors
_SHAPES = [
    [[1, 1, 1, 1]],                        # I
    [[1, 1], [1, 1]],                      # O
    [[0, 1, 0], [1, 1, 1]],               # T
    [[0, 1, 1], [1, 1, 0]],               # S
    [[1, 1, 0], [0, 1, 1]],               # Z
    [[1, 0, 0], [1, 1, 1]],               # J
    [[0, 0, 1], [1, 1, 1]],               # L
]
_COLORS = [CYAN_500, WARNING, INFO, SUCCESS, ERROR, CYAN_600, TEXT_SECONDARY]
_LABELS = ["I", "O", "T", "S", "Z", "J", "L"]

_BASE_TICK = 0.5    # seconds per gravity step at level 0
_LEVEL_FACTOR = 0.04


def _rotate(shape: list[list[int]]) -> list[list[int]]:
    return [list(row) for row in zip(*shape[::-1])]


def _can_place(board: list[list], shape: list[list[int]], x: int, y: int) -> bool:
    for r, row in enumerate(shape):
        for c, v in enumerate(row):
            if v:
                nx, ny = x + c, y + r
                if nx < 0 or nx >= _BOARD_W or ny >= _BOARD_H:
                    return False
                if ny >= 0 and board[ny][nx] is not None:
                    return False
    return True


def _merge(board: list[list], shape: list[list[int]], x: int, y: int, color: tuple) -> None:
    for r, row in enumerate(shape):
        for c, v in enumerate(row):
            if v:
                nx, ny = x + c, y + r
                if ny >= 0:
                    board[ny][nx] = color


def _clear_lines(board: list[list]) -> tuple[list[list], int]:
    kept = [row for row in board if any(cell is None for cell in row)]
    cleared = _BOARD_H - len(kept)
    for _ in range(cleared):
        kept.insert(0, [None] * _BOARD_W)
    return kept, cleared


def _new_piece() -> tuple[int, list[list[int]], tuple]:
    idx = random.randrange(len(_SHAPES))
    return idx, [row[:] for row in _SHAPES[idx]], _COLORS[idx]


def _empty_board() -> list[list]:
    return [[None] * _BOARD_W for _ in range(_BOARD_H)]


@flint_tool
class TetrisTool:
    id = "tetris"
    name = "Tetris"
    category = "Games"
    icon = chr(0xF11B)  # fa-gamepad

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = False
        self._board: list[list] = _empty_board()
        self._piece_idx = 0
        self._piece: list[list[int]] = []
        self._piece_color: tuple = CYAN_500
        self._piece_x = 0
        self._piece_y = 0
        self._next_idx = 0
        self._next_shape: list[list[int]] = []
        self._score = 0
        self._lines = 0
        self._level = 0
        self._game_over = False

    def _reset(self) -> None:
        self._board = _empty_board()
        self._score = 0
        self._lines = 0
        self._level = 0
        self._game_over = False
        ni, ns, _ = _new_piece()
        self._next_idx = ni
        self._next_shape = ns
        self._spawn_piece()

    def _spawn_piece(self) -> None:
        idx, shape, color = self._next_idx, [r[:] for r in self._next_shape], _COLORS[self._next_idx]
        ni, ns, _ = _new_piece()
        self._next_idx = ni
        self._next_shape = ns
        self._piece_idx = idx
        self._piece = shape
        self._piece_color = color
        self._piece_x = _BOARD_W // 2 - len(shape[0]) // 2
        self._piece_y = -len(shape)
        if not _can_place(self._board, shape, self._piece_x, 0):
            self._game_over = True

    def init(self, ctx: FlintContext) -> None:
        self._stop = False
        with self._lock:
            self._reset()
        threading.Thread(target=self._loop, daemon=True).start()

    def _tick_interval(self) -> float:
        return max(0.08, _BASE_TICK - self._level * _LEVEL_FACTOR)

    def _loop(self) -> None:
        while not self._stop:
            interval = self._tick_interval()
            t0 = time.monotonic()
            with self._lock:
                if not self._game_over:
                    self._gravity()
            elapsed = time.monotonic() - t0
            deadline = time.monotonic() + max(0.0, interval - elapsed)
            while not self._stop and time.monotonic() < deadline:
                time.sleep(0.02)

    def _gravity(self) -> None:
        ny = self._piece_y + 1
        if _can_place(self._board, self._piece, self._piece_x, ny):
            self._piece_y = ny
        else:
            self._lock_piece()

    def _lock_piece(self) -> None:
        _merge(self._board, self._piece, self._piece_x, self._piece_y, self._piece_color)
        self._board, cleared = _clear_lines(self._board)
        self._lines += cleared
        self._score += [0, 100, 300, 500, 800][min(cleared, 4)] * (self._level + 1)
        self._level = self._lines // 10
        self._spawn_piece()

    def deinit(self, ctx: FlintContext) -> None:
        self._stop = True

    def _draw_cell(self, draw: ScaledDraw, px: int, py: int, color: tuple) -> None:
        draw.rectangle([(px + 1, py + 1), (px + _CELL - 1, py + _CELL - 1)], fill=color)

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        from flint.ui.theme import Theme
        _t = theme or Theme()
        w, h = img.width, img.height
        font_sm = load_font("sm")
        font_xs = load_font("xs")

        draw.rectangle([(0, 0), (w, h)], fill=VOID)

        # Header
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
        draw.text((_PAD_X, 3), "TETRIS", font=font_sm, fill=TEXT_ACCENT)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700, width=1)

        with self._lock:
            board = [row[:] for row in self._board]
            piece = [row[:] for row in self._piece]
            px = self._piece_x
            py = self._piece_y
            pcolor = self._piece_color
            nidx = self._next_idx
            nshape = [row[:] for row in self._next_shape]
            score = self._score
            lines = self._lines
            level = self._level
            game_over = self._game_over

        # Board background
        bx1 = _OX
        by1 = _OY
        bx2 = bx1 + _BOARD_W * _CELL
        by2 = by1 + _BOARD_H * _CELL
        draw.rectangle([(bx1 - 1, by1 - 1), (bx2, by2)], fill=BG_PRIMARY, outline=STONE_600)

        # Faint grid
        for gc in range(1, _BOARD_W):
            lx = bx1 + gc * _CELL
            draw.line([(lx, by1), (lx, by2 - 1)], fill=STONE_800, width=1)
        for gr in range(1, _BOARD_H):
            ly = by1 + gr * _CELL
            draw.line([(bx1, ly), (bx2 - 1, ly)], fill=STONE_800, width=1)

        # Board cells
        for r in range(_BOARD_H):
            for c in range(_BOARD_W):
                cell = board[r][c]
                if cell is not None:
                    self._draw_cell(draw, bx1 + c * _CELL, by1 + r * _CELL, cell)

        # Current piece (may be partially above board)
        for r, row in enumerate(piece):
            for c, v in enumerate(row):
                if v:
                    cy = py + r
                    if cy >= 0:
                        self._draw_cell(draw, bx1 + (px + c) * _CELL, by1 + cy * _CELL, pcolor)

        # Side panel
        sx = _PANEL_X
        sy = _OY + 2
        draw.text((sx, sy), "SCORE", font=font_xs, fill=TEXT_MUTED)
        sy += 11
        draw.text((sx, sy), str(score), font=font_sm, fill=TEXT_PRIMARY)
        sy += 16
        draw.text((sx, sy), "LVL", font=font_xs, fill=TEXT_MUTED)
        sy += 11
        draw.text((sx, sy), str(level), font=font_sm, fill=SUCCESS)
        sy += 16
        draw.text((sx, sy), "LINES", font=font_xs, fill=TEXT_MUTED)
        sy += 11
        draw.text((sx, sy), str(lines), font=font_sm, fill=INFO)
        sy += 18
        draw.line([(sx, sy), (w - _PAD_X, sy)], fill=STONE_700, width=1)
        sy += 4
        draw.text((sx, sy), "NEXT", font=font_xs, fill=TEXT_MUTED)
        sy += 11
        ncolor = _COLORS[nidx]
        for r, row in enumerate(nshape):
            for c, v in enumerate(row):
                if v:
                    self._draw_cell(draw, sx + c * _CELL, sy + r * _CELL, ncolor)

        if game_over:
            ov_x = bx1 + 2
            ov_y = by1 + _BOARD_H * _CELL // 2 - 14
            ov_w = _BOARD_W * _CELL - 4
            draw.rectangle([(ov_x, ov_y), (ov_x + ov_w, ov_y + 28)], fill=BG_SECONDARY)
            draw.rectangle([(ov_x, ov_y), (ov_x + ov_w, ov_y + 28)], outline=ERROR)
            draw.text((ov_x + 4, ov_y + 4), "GAME OVER", font=font_sm, fill=ERROR)
            draw.text((ov_x + 4, ov_y + 17), "OK to restart", font=font_xs, fill=WARNING)

        render_key_hints(draw, img, hints=[("◄ ►", "Move"), ("TAB", "Rotate"), ("▼", "Drop"), ("BACK", "Exit")])

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        with self._lock:
            if key == "OK" and self._game_over:
                self._reset()
                return None
            if self._game_over:
                return None
            if key == "LEFT":
                nx = self._piece_x - 1
                if _can_place(self._board, self._piece, nx, self._piece_y):
                    self._piece_x = nx
            elif key == "RIGHT":
                nx = self._piece_x + 1
                if _can_place(self._board, self._piece, nx, self._piece_y):
                    self._piece_x = nx
            elif key == "DOWN":
                # Soft drop one row
                ny = self._piece_y + 1
                if _can_place(self._board, self._piece, self._piece_x, ny):
                    self._piece_y = ny
                else:
                    self._lock_piece()
            elif key == "UP":
                # Hard drop
                ny = self._piece_y
                while _can_place(self._board, self._piece, self._piece_x, ny + 1):
                    ny += 1
                self._piece_y = ny
                self._lock_piece()
            elif key in ("KEY1", "TAB"):
                rotated = _rotate(self._piece)
                if _can_place(self._board, rotated, self._piece_x, self._piece_y):
                    self._piece = rotated
        return None
