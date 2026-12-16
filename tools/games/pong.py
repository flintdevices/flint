from __future__ import annotations

import random
import threading
import time
from typing import TYPE_CHECKING


from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import (
    SUCCESS, WARNING, ERROR,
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

_GW = 312   # game area width (320 - 2*PAD_X)
_GH = 128   # game area height (leaves room for header + hint bar)
_GX = _PAD_X
_GY = _HEADER_H + _PAD_Y

_PADDLE_W = 4
_PADDLE_H = 22
_BALL_SIZE = 5
_PADDLE_SPEED = 4
_INIT_BALL_SPEED = 2.5
_SPEED_INC = 0.12
_MAX_SPEED = 6.0
_AI_SPEED = 2.2
_WIN_SCORE = 7
_FPS = 30
_FRAME = 1.0 / _FPS


def _make_state() -> dict:
    return {
        "player_y": float(_GH // 2 - _PADDLE_H // 2),
        "ai_y":     float(_GH // 2 - _PADDLE_H // 2),
        "ball_x":   float(_GW // 2),
        "ball_y":   float(_GH // 2),
        "ball_dx":  _INIT_BALL_SPEED * random.choice([-1, 1]),
        "ball_dy":  _INIT_BALL_SPEED * random.choice([-0.7, 0.7]),
        "speed":    _INIT_BALL_SPEED,
        "p_score":  0,
        "ai_score": 0,
        "paused":   True,
        "game_over": False,
    }


def _step_ball(s: dict) -> dict:
    if s["paused"] or s["game_over"]:
        return s

    bx = s["ball_x"] + s["ball_dx"]
    by = s["ball_y"] + s["ball_dy"]
    dx = s["ball_dx"]
    dy = s["ball_dy"]
    speed = s["speed"]
    p_score = s["p_score"]
    ai_score = s["ai_score"]
    game_over = False

    # Top / bottom wall
    if by <= 0:
        by = 0.0
        dy = abs(dy)
    elif by + _BALL_SIZE >= _GH:
        by = float(_GH - _BALL_SIZE)
        dy = -abs(dy)

    # Player paddle (left)
    px = 8
    if (bx <= px + _PADDLE_W and bx >= px and
            by + _BALL_SIZE >= s["player_y"] and
            by <= s["player_y"] + _PADDLE_H):
        bx = float(px + _PADDLE_W)
        speed = min(speed + _SPEED_INC, _MAX_SPEED)
        ratio = (by - s["player_y"]) / _PADDLE_H - 0.5
        dx = speed
        dy = ratio * speed * 1.5

    # AI paddle (right)
    ax = _GW - 8 - _PADDLE_W
    if (bx + _BALL_SIZE >= ax and
            bx + _BALL_SIZE <= ax + _PADDLE_W + 2 and
            by + _BALL_SIZE >= s["ai_y"] and
            by <= s["ai_y"] + _PADDLE_H):
        bx = float(ax - _BALL_SIZE)
        speed = min(speed + _SPEED_INC, _MAX_SPEED)
        ratio = (by - s["ai_y"]) / _PADDLE_H - 0.5
        dx = -speed
        dy = ratio * speed * 1.5

    # Scoring
    if bx < 0:
        ai_score += 1
        bx, by = float(_GW // 2), float(_GH // 2)
        speed = _INIT_BALL_SPEED
        dx = speed
        dy = _INIT_BALL_SPEED * random.choice([-0.7, 0.7])
        if ai_score >= _WIN_SCORE:
            game_over = True
    elif bx > _GW:
        p_score += 1
        bx, by = float(_GW // 2), float(_GH // 2)
        speed = _INIT_BALL_SPEED
        dx = -speed
        dy = _INIT_BALL_SPEED * random.choice([-0.7, 0.7])
        if p_score >= _WIN_SCORE:
            game_over = True

    return {**s, "ball_x": bx, "ball_y": by, "ball_dx": dx, "ball_dy": dy,
            "speed": speed, "p_score": p_score, "ai_score": ai_score, "game_over": game_over}


def _step_ai(s: dict) -> dict:
    if s["paused"] or s["game_over"]:
        return s
    center = s["ai_y"] + _PADDLE_H / 2
    target = s["ball_y"] + _BALL_SIZE / 2
    diff = target - center
    new_ay = s["ai_y"]
    if abs(diff) > 3:
        new_ay += _AI_SPEED if diff > 0 else -_AI_SPEED
    new_ay = max(0.0, min(float(_GH - _PADDLE_H), new_ay))
    return {**s, "ai_y": new_ay}


@flint_tool
class PongTool:
    id = "pong"
    name = N_("Pong")
    category = N_("Games")
    icon = chr(0xF11B)  # fa-gamepad
    help_text = N_("""\
Classic two-paddle Pong game.

# Controls
UP / DOWN   Move paddle
OK          Pause / resume
ESC         Exit
""")

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = False
        self._state: dict = _make_state()

    def init(self, ctx: FlintContext) -> None:
        self._stop = False
        with self._lock:
            self._state = _make_state()
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self) -> None:
        while not self._stop:
            t0 = time.monotonic()
            with self._lock:
                s = self._state
                s = _step_ball(s)
                s = _step_ai(s)
                self._state = s
            elapsed = time.monotonic() - t0
            deadline = time.monotonic() + max(0.0, _FRAME - elapsed)
            while not self._stop and time.monotonic() < deadline:
                time.sleep(0.01)

    def deinit(self, ctx: FlintContext) -> None:
        self._stop = True

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height
        font_sm = _default_font(_t.font_size_sm)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        draw_tool_header(c, img, tr("PONG"), title_color=_t.accent, bg_color=_t.status_bg)

        with self._lock:
            s = dict(self._state)

        score_txt = f"{s['p_score']}  —  {s['ai_score']}"
        sw = len(score_txt) * 7
        c.text((w // 2 - sw // 2, 3), score_txt, font=font_sm, fill=_t.fg)

        Canvas(painter=lambda draw, img, rect: self._paint_game(draw, rect, s, _t)).render(
            c, img, (_GX, _GY, _GW, _GH)
        )

        render_key_hints(c, img, hints=[("▲▼", tr("Move")), ("OK", tr("Start")), ("TAB", tr("Reset")), ("ESC", tr("Exit"))], text_color=_t.muted)

    def _paint_game(self, c, rect, s, _t) -> None:
        x, y, w, h = rect
        c.rectangle([(0, 0), (w - 1, h - 1)], fill=_t.status_bg, outline=_t.muted)

        # Center dashes
        for yy in range(4, h, 8):
            c.line([(w // 2, yy), (w // 2, min(yy + 4, h))], fill=_t.muted, width=1)

        # Player paddle
        py1 = int(s["player_y"])
        c.rectangle([(8, py1), (8 + _PADDLE_W, py1 + _PADDLE_H)], fill=_t.accent)

        # AI paddle
        ax = w - 8 - _PADDLE_W
        ay1 = int(s["ai_y"])
        c.rectangle([(ax, ay1), (ax + _PADDLE_W, ay1 + _PADDLE_H)], fill=WARNING)

        # Ball
        bx = int(s["ball_x"])
        by = int(s["ball_y"])
        c.rectangle([(bx, by), (bx + _BALL_SIZE, by + _BALL_SIZE)], fill=SUCCESS)

        # Overlays
        font_sm = _default_font(_t.font_size_sm)
        font_xs = _default_font(_t.font_size_xs)
        if s["paused"] and not s["game_over"]:
            mid_x = w // 2
            c.text((mid_x - 20, h // 2 - 8), tr("PAUSED"), font=font_sm, fill=_t.muted)
            c.text((mid_x - 28, h // 2 + 4), tr("OK to start"), font=font_xs, fill=_t.muted)

        if s["game_over"]:
            winner = tr("YOU WIN!") if s["p_score"] >= _WIN_SCORE else tr("AI WINS")
            ov_x = w // 2 - 40
            ov_y = h // 2 - 14
            color = SUCCESS if s["p_score"] >= _WIN_SCORE else ERROR
            draw_banner(c, (ov_x, ov_y, ov_x + 80, ov_y + 28), winner, tr("OK=restart"), color)

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        with self._lock:
            s = self._state
            if key == "TAB":
                self._state = _make_state()
                return None
            if key == "OK":
                if s["game_over"]:
                    self._state = _make_state()
                else:
                    self._state = {**s, "paused": not s["paused"]}
                return None
            if not s["paused"] and not s["game_over"]:
                new_py = s["player_y"]
                if key == "UP":
                    new_py = max(0.0, new_py - _PADDLE_SPEED)
                elif key == "DOWN":
                    new_py = min(float(_GH - _PADDLE_H), new_py + _PADDLE_SPEED)
                self._state = {**s, "player_y": new_py}
        return None
