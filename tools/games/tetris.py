from __future__ import annotations

import random
import threading
import time
from typing import TYPE_CHECKING


from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import (
    SUCCESS, WARNING, ERROR, INFO,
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

_BOARD_W = 10
_BOARD_H = 20
_CELL = 6
_OX = _PAD_X + 2          # board origin X (px)
_OY = _HEADER_H + _PAD_Y  # board origin Y (px)
_PANEL_X = _OX + _BOARD_W * _CELL + 6   # right side panel start

# Tetrominoes: shape matrices and theme-token colors
_DEFAULT_THEME = Theme()
_SHAPES = [
    [[1, 1, 1, 1]],                        # I
    [[1, 1], [1, 1]],                      # O
    [[0, 1, 0], [1, 1, 1]],               # T
    [[0, 1, 1], [1, 1, 0]],               # S
    [[1, 1, 0], [0, 1, 1]],               # Z
    [[1, 0, 0], [1, 1, 1]],               # J
    [[0, 0, 1], [1, 1, 1]],               # L
]
_COLORS = [_DEFAULT_THEME.accent, WARNING, INFO, SUCCESS, ERROR, _DEFAULT_THEME.accent, _DEFAULT_THEME.muted]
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
    name = N_("Tetris")
    category = N_("Games")
    icon = chr(0xF11B)  # fa-gamepad
    help_text = N_("""\
Classic Tetris block-stacking game.

# Controls
LEFT / RIGHT   Move piece
UP             Rotate
DOWN           Drop faster
OK             Pause / resume
ESC            Exit
""")

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = False
        self._board: list[list] = _empty_board()
        self._piece_idx = 0
        self._piece: list[list[int]] = []
        self._piece_color: tuple = _DEFAULT_THEME.accent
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

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        draw_tool_header(c, img, tr("TETRIS"), title_color=_t.accent, bg_color=_t.status_bg)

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

        board_rect = (_OX, _OY, _BOARD_W * _CELL, _BOARD_H * _CELL)
        Canvas(painter=lambda draw, img, rect: self._paint_board(
            draw, rect, board, piece, px, py, pcolor, game_over, _t
        )).render(c, img, board_rect)

        panel_rect = (_PANEL_X, _OY, w - _PANEL_X - _PAD_X, _BOARD_H * _CELL)
        Canvas(painter=lambda draw, img, rect: self._paint_panel(
            draw, rect, score, level, lines, nidx, nshape, _t
        )).render(c, img, panel_rect)

        render_key_hints(c, img, hints=[("◄ ►", tr("Move")), ("TAB", tr("Rotate")), ("▼", tr("Drop")), ("ESC", tr("Exit"))], text_color=_t.muted)

    def _paint_board(self, c, rect, board, piece, px, py, pcolor, game_over, _t) -> None:
        x, y, w, h = rect
        c.rectangle([(0, 0), (w, h)], fill=_t.status_bg, outline=_t.muted)

        # Faint grid
        for gc in range(1, _BOARD_W):
            lx = gc * _CELL
            c.line([(lx, 0), (lx, h - 1)], fill=_t.bg, width=1)
        for gr in range(1, _BOARD_H):
            ly = gr * _CELL
            c.line([(0, ly), (w - 1, ly)], fill=_t.bg, width=1)

        # Board cells
        for r in range(_BOARD_H):
            for col in range(_BOARD_W):
                cell = board[r][col]
                if cell is not None:
                    cx = col * _CELL
                    cy = r * _CELL
                    c.rectangle([(cx + 1, cy + 1), (cx + _CELL - 1, cy + _CELL - 1)], fill=cell)

        # Current piece
        for r, row in enumerate(piece):
            for col, v in enumerate(row):
                if v:
                    ry = py + r
                    if ry >= 0:
                        cx = (px + col) * _CELL
                        cy = ry * _CELL
                        c.rectangle([(cx + 1, cy + 1), (cx + _CELL - 1, cy + _CELL - 1)], fill=pcolor)

        if game_over:
            ov_x = 2
            ov_y = h // 2 - 14
            ov_w = w - 4
            draw_banner(c, (ov_x, ov_y, ov_x + ov_w, ov_y + 28), tr("GAME OVER"), tr("OK to restart"), ERROR)

    def _paint_panel(self, c, rect, score, level, lines, nidx, nshape, _t) -> None:
        font_xs = _default_font(_t.font_size_xs)
        font_sm = _default_font(_t.font_size_sm)
        x, y, w, h = rect
        sy = 2
        c.text((0, sy), tr("SCORE"), font=font_xs, fill=_t.muted)
        sy += 11
        c.text((0, sy), str(score), font=font_sm, fill=_t.fg)
        sy += 16
        c.text((0, sy), tr("LVL"), font=font_xs, fill=_t.muted)
        sy += 11
        c.text((0, sy), str(level), font=font_sm, fill=SUCCESS)
        sy += 16
        c.text((0, sy), tr("LINES"), font=font_xs, fill=_t.muted)
        sy += 11
        c.text((0, sy), str(lines), font=font_sm, fill=INFO)
        sy += 18
        c.line([(0, sy), (w, sy)], fill=_t.muted, width=1)
        sy += 4
        c.text((0, sy), tr("NEXT"), font=font_xs, fill=_t.muted)
        sy += 11
        ncolor = _COLORS[nidx]
        for r, row in enumerate(nshape):
            for col, v in enumerate(row):
                if v:
                    cx = col * _CELL
                    cy = sy + r * _CELL
                    c.rectangle([(cx + 1, cy + 1), (cx + _CELL - 1, cy + _CELL - 1)], fill=ncolor)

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
            elif key == "TAB":
                rotated = _rotate(self._piece)
                if _can_place(self._board, rotated, self._piece_x, self._piece_y):
                    self._piece = rotated
        return None
