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
    name = "Pong"
    category = "Games"
    icon = chr(0xF11B)  # fa-gamepad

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

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        from flint.ui.theme import Theme
        _t = theme or Theme()
        w, h = img.width, img.height
        font_sm = load_font("sm")
        font_xs = load_font("xs")

        draw.rectangle([(0, 0), (w, h)], fill=VOID)

        # Header with score
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
        draw.text((_PAD_X, 3), "PONG", font=font_sm, fill=TEXT_ACCENT)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700, width=1)

        with self._lock:
            s = dict(self._state)

        score_txt = f"{s['p_score']}  —  {s['ai_score']}"
        sw = len(score_txt) * 7
        draw.text((w // 2 - sw // 2, 3), score_txt, font=font_sm, fill=TEXT_PRIMARY)

        # Game area border
        gx1, gy1 = _GX, _GY
        gx2 = gx1 + _GW
        gy2 = gy1 + _GH
        draw.rectangle([(gx1, gy1), (gx2, gy2)], fill=BG_PRIMARY, outline=STONE_600)

        # Center dashed line
        for yy in range(gy1 + 4, gy2, 8):
            draw.line([(gx1 + _GW // 2, yy), (gx1 + _GW // 2, min(yy + 4, gy2))],
                      fill=STONE_700, width=1)

        # Player paddle
        px = gx1 + 8
        py1 = gy1 + int(s["player_y"])
        draw.rectangle([(px, py1), (px + _PADDLE_W, py1 + _PADDLE_H)], fill=CYAN_500)

        # AI paddle
        ax = gx1 + _GW - 8 - _PADDLE_W
        ay1 = gy1 + int(s["ai_y"])
        draw.rectangle([(ax, ay1), (ax + _PADDLE_W, ay1 + _PADDLE_H)], fill=WARNING)

        # Ball
        bx = gx1 + int(s["ball_x"])
        by = gy1 + int(s["ball_y"])
        draw.rectangle([(bx, by), (bx + _BALL_SIZE, by + _BALL_SIZE)], fill=SUCCESS)

        # Overlays
        if s["paused"] and not s["game_over"]:
            mid_x = gx1 + _GW // 2
            draw.text((mid_x - 20, gy1 + _GH // 2 - 8), "PAUSED", font=font_sm, fill=TEXT_MUTED)
            draw.text((mid_x - 28, gy1 + _GH // 2 + 4), "OK to start", font=font_xs, fill=TEXT_MUTED)

        if s["game_over"]:
            winner = "YOU WIN!" if s["p_score"] >= _WIN_SCORE else "AI WINS"
            ov_x = gx1 + _GW // 2 - 40
            ov_y = gy1 + _GH // 2 - 14
            draw.rectangle([(ov_x, ov_y), (ov_x + 80, ov_y + 28)], fill=BG_SECONDARY)
            draw.rectangle([(ov_x, ov_y), (ov_x + 80, ov_y + 28)],
                           outline=SUCCESS if s["p_score"] >= _WIN_SCORE else ERROR)
            draw.text((ov_x + 6, ov_y + 4), winner, font=font_sm,
                      fill=SUCCESS if s["p_score"] >= _WIN_SCORE else ERROR)
            draw.text((ov_x + 4, ov_y + 17), "OK=restart", font=font_xs, fill=WARNING)

        render_key_hints(draw, img, hints=[("▲▼", "Move"), ("OK", "Start"), ("TAB", "Reset"), ("BACK", "Exit")])

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        with self._lock:
            s = self._state
            if key in ("KEY1", "TAB"):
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
