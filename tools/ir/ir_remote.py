"""IR Remote — learn buttons from a real remote, save them, and send them later."""
from __future__ import annotations

import threading
import time
from functools import partial
from typing import Any

from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import SUCCESS, WARNING
from flint.ui.key_hints import HINT_H, render_key_hints
from flint.ui.primitives import HEADER_H, draw_alert, draw_badge, draw_tool_header
from flint.ui.theme import Theme
from pixie.widgets import ROW_H, Modal, ProgressBar, PulseTrain, RadarPulse, StepTracker
from pixie.widgets.string_editor import StringEditor
from tools.ir._remotes import RemoteStore, button_data, clean_name
from tools.ir._visuals import anim_phase, clip, durations_of, signal_detail

_PAD_X = 4
_PAD_Y = 4
_STEPS_H = 30
_LEARN_STEPS = ["Listen", "Name", "Save"]
_RECEIVE_TIMEOUT_S = 10.0
_SENT_FLASH_S = 1.2

# Screens
_MENU, _NAME_REMOTE, _LEARN, _NAME_BUTTON, _REMOTE = (
    "menu", "name_remote", "learn", "name_button", "remote",
)


@flint_tool
class IrRemoteTool:
    id = "ir_remote"
    name = "IR Remote"
    category = "IR"
    icon = ""  # fa-tv
    help_text = """# IR Remote
Turns the device into a remote control. Teach it each button of a real
remote (TV, fan, AC...) once, then use it any time.

# How to use
1. Pick "+ New remote" and give it a name.
2. Listen: point the real remote at the device and press ONE button.
3. Name that button and save it. Repeat for the other buttons.
4. Open the remote and press OK on a button to send it.

# Controls
UP/DOWN  Move
OK       Open / send / confirm
TAB      Teach another button
F2       Delete the selected remote or button
BACK     Back / exit
"""

    def __init__(self) -> None:
        self._ctx: Any = None
        self._store: RemoteStore | None = None
        self._lock = threading.Lock()
        self._gen = 0                       # bumped to orphan a running worker
        self._screen = _MENU
        self._remotes: dict[str, list[dict]] = {}
        self._names: list[str] = []
        self._sel = 0                       # menu or button selection
        self._remote = ""                   # remote being viewed / learned into
        self._editor = StringEditor("")
        self._listening = False
        self._listen_started = 0.0
        self._captured: dict | None = None  # {"freq", "data"}
        self._error: str | None = None
        self._sending = False
        self._sent_at: float | None = None
        self._sent_data: bytes = b""
        self._modal: Modal | None = None

    # ------------------------------------------------------------------ #
    # Contract                                                            #
    # ------------------------------------------------------------------ #

    def init(self, ctx: Any) -> None:
        self._orphan_worker()
        self._ctx = ctx
        self._store = RemoteStore(ctx.hal, ctx)
        self._screen = _MENU
        self._sel = 0
        self._remote = ""
        self._captured = None
        self._error = None
        self._listening = False
        self._sending = False
        self._sent_at = None
        self._modal = None
        self._reload()

    def deinit(self, ctx: Any) -> None:
        self._orphan_worker()
        self._listening = False
        self._sending = False

    def _orphan_worker(self) -> None:
        with self._lock:
            self._gen += 1

    def _reload(self) -> None:
        if self._store is None:
            return
        self._remotes = self._store.load()
        self._names = sorted(self._remotes, key=str.lower)

    def _buttons(self) -> list[dict]:
        return self._remotes.get(self._remote, [])

    # ------------------------------------------------------------------ #
    # Input                                                               #
    # ------------------------------------------------------------------ #

    def on_key(self, ctx: Any, key: str) -> str | None:
        if self._modal is not None and self._modal.active:
            self._modal.on_key(key)
            if not self._modal.active:
                self._modal = None
            return None
        handler = {
            _MENU: self._key_menu,
            _NAME_REMOTE: self._key_name_remote,
            _LEARN: self._key_learn,
            _NAME_BUTTON: self._key_name_button,
            _REMOTE: self._key_remote,
        }[self._screen]
        return handler(key)

    def _move(self, key: str, count: int) -> None:
        if count and key == "UP":
            self._sel = (self._sel - 1) % count
        elif count and key == "DOWN":
            self._sel = (self._sel + 1) % count

    def _key_menu(self, key: str) -> str | None:
        rows = len(self._names) + 1             # saved remotes + "+ New remote"
        if key in ("UP", "DOWN"):
            self._move(key, rows)
        elif key == "OK":
            if self._sel < len(self._names):
                self._remote = self._names[self._sel]
                self._sel = 0
                self._screen = _REMOTE
            else:
                self._editor = StringEditor("")
                self._screen = _NAME_REMOTE
        elif key == "F2" and self._sel < len(self._names):
            name = self._names[self._sel]
            self._modal = Modal(
                "Delete remote?", f"{clip(name, 20)} and all its buttons.",
                on_result=partial(self._do_delete_remote, name=name),
            )
        elif key == "BACK":
            return "BACK"
        return None

    def _do_delete_remote(self, yes: bool, *, name: str) -> None:
        if yes and self._store is not None:
            self._store.delete_remote(name)
            self._reload()
            self._sel = min(self._sel, len(self._names))

    def _key_name_remote(self, key: str) -> str | None:
        result = self._editor.on_key(key)
        if result is True:
            name = clean_name(self._editor.value)
            if name:
                self._remote = name
                self._start_learn()
        elif result is False:
            self._screen = _MENU
        return None

    def _start_learn(self) -> None:
        self._captured = None
        self._error = None
        self._screen = _LEARN
        with self._lock:
            self._gen += 1
            gen = self._gen
        self._listen_started = time.monotonic()
        self._listening = True
        threading.Thread(target=self._listen_worker, args=(gen,), daemon=True).start()

    def _key_learn(self, key: str) -> str | None:
        if key == "BACK":
            self._orphan_worker()
            self._listening = False
            self._reload()
            self._screen = _REMOTE if self._remote in self._remotes else _MENU
            self._sel = 0
        elif key in ("OK", "TAB") and not self._listening:
            if self._captured is not None and key == "OK":
                self._editor = StringEditor(f"Button {len(self._buttons()) + 1}")
                self._screen = _NAME_BUTTON
            else:
                self._start_learn()             # retry after error / re-listen
        return None

    def _key_name_button(self, key: str) -> str | None:
        result = self._editor.on_key(key)
        if result is True and self._captured and self._store is not None:
            name = clean_name(self._editor.value)
            if name:
                self._store.add_button(
                    self._remote, name, self._captured["freq"], self._captured["data"],
                )
                self._reload()
                self._sel = next(
                    (i for i, b in enumerate(self._buttons()) if b["name"] == name), 0
                )
                self._captured = None
                self._screen = _REMOTE
        elif result is False:
            self._screen = _LEARN
        return None

    def _key_remote(self, key: str) -> str | None:
        buttons = self._buttons()
        if key in ("UP", "DOWN"):
            self._move(key, len(buttons))
        elif key == "OK" and buttons and not self._sending:
            self._send(buttons[self._sel])
        elif key == "TAB":
            self._start_learn()
        elif key == "F2" and buttons:
            name = buttons[self._sel]["name"]
            self._modal = Modal(
                "Delete button?", clip(name, 24),
                on_result=partial(self._do_delete_button, name=name),
            )
        elif key == "BACK":
            self._screen = _MENU
            self._sel = 0
            self._reload()
        return None

    def _do_delete_button(self, yes: bool, *, name: str) -> None:
        if yes and self._store is not None:
            self._store.delete_button(self._remote, name)
            self._reload()
            if self._remote not in self._remotes:
                self._screen = _MENU
                self._sel = 0
            else:
                self._sel = min(self._sel, len(self._buttons()) - 1)

    # ------------------------------------------------------------------ #
    # Workers                                                             #
    # ------------------------------------------------------------------ #

    def _listen_worker(self, gen: int) -> None:
        captured, error = None, None
        try:
            got = self._ctx.hal.ir_receive(_RECEIVE_TIMEOUT_S) if self._ctx else None
            if got and got.get("data"):
                captured = {"freq": int(got.get("freq") or 38000), "data": bytes(got["data"])}
            else:
                error = "nothing"
        except Exception as exc:  # noqa: BLE001 — surfaced on screen
            error = str(exc) or type(exc).__name__
        with self._lock:
            if gen != self._gen:
                return
            self._captured, self._error = captured, error
            self._listening = False

    def _send(self, button: dict) -> None:
        with self._lock:
            self._gen += 1
            gen = self._gen
        self._sending = True
        self._error = None
        self._sent_at = None
        self._sent_data = button_data(button)
        threading.Thread(target=self._send_worker, args=(gen, button), daemon=True).start()

    def _send_worker(self, gen: int, button: dict) -> None:
        error = None
        try:
            if self._ctx is not None:
                self._ctx.hal.ir_send(button_data(button), int(button["freq"]), button.get("duty"))
        except Exception as exc:  # noqa: BLE001
            error = str(exc) or type(exc).__name__
        with self._lock:
            if gen != self._gen:
                return
            self._sending = False
            self._error = error
            if error is None:
                self._sent_at = time.monotonic()

    # ------------------------------------------------------------------ #
    # Render                                                              #
    # ------------------------------------------------------------------ #

    def render(self, c, img, theme=None) -> None:
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, "IR REMOTE", title_color=t.accent, bg_color=t.status_bg)
        top = HEADER_H + _PAD_Y
        body = (_PAD_X, top, w - 2 * _PAD_X, h - HINT_H - _PAD_Y - top)
        {
            _MENU: self._render_menu,
            _NAME_REMOTE: self._render_name_remote,
            _LEARN: self._render_learn,
            _NAME_BUTTON: self._render_name_button,
            _REMOTE: self._render_remote,
        }[self._screen](c, img, t, body)
        if self._modal is not None and self._modal.active:
            self._modal.render(c, img)

    def _hints(self, c, img, t, hints) -> None:
        render_key_hints(c, img, hints=hints, text_color=t.muted)

    def _render_list(self, c, t, body, rows: list[tuple[str, str]], sel: int) -> None:
        x, y, w, h = body
        font = _default_font(t.font_size_sm)
        xs = _default_font(t.font_size_xs)
        visible = max(1, h // (ROW_H + 2))
        start = max(0, min(sel - visible // 2, len(rows) - visible))
        for i, (label, tag) in enumerate(rows[start:start + visible]):
            ry = y + i * (ROW_H + 2)
            active = start + i == sel
            if active:
                c.rectangle([(x, ry), (x + w - 1, ry + ROW_H)], outline=t.accent)
            c.text((x + 4, ry + 2), clip(label, 22), font=font, fill=t.accent if active else t.fg)
            if tag:
                c.text((x + w - 4 - int(xs.getlength(tag)), ry + 3), tag, font=xs, fill=t.muted)

    def _render_menu(self, c, img, t, body) -> None:
        x, y, w, h = body
        rows = [(n, f"{len(self._remotes[n])} btn") for n in self._names]
        rows.append(("+ New remote", ""))
        if not self._names:
            draw_alert(img, (x, y, x + w, y + 18), "No remotes yet. Create one!",
                       draw=c, variant="info")
            self._render_list(c, t, (x, y + 24, w, h - 24), rows, self._sel)
            self._hints(c, img, t, [("OK", "Create"), ("BACK", "Exit")])
        else:
            self._render_list(c, t, body, rows, self._sel)
            self._hints(c, img, t, [("OK", "Open"), ("F2", "Delete"), ("BACK", "Exit")])

    def _render_editor(self, c, img, t, body, prompt: str, hint: str) -> None:
        x, y, w, h = body
        small = _default_font(t.font_size_xs)
        c.text((x, y + 2), prompt, font=_default_font(t.font_size_sm), fill=t.fg)
        c.rectangle([(x, y + 22), (x + w - 1, y + 44)], outline=t.accent)
        c.text((x + 6, y + 27), self._editor.display, font=_default_font(t.font_size_md), fill=t.fg)
        c.text((x, y + 52), hint, font=small, fill=t.muted)

    def _render_name_remote(self, c, img, t, body) -> None:
        self._render_editor(
            c, img, t, body, "Name this remote",
            "e.g. Living room TV. Type, or UP/DOWN to pick letters.",
        )
        self._hints(c, img, t, [("OK", "Next"), ("BACK", "Cancel")])

    def _render_name_button(self, c, img, t, body) -> None:
        x, y, w, h = body
        StepTracker(_LEARN_STEPS, 1).render(c, img, (x, y, w, _STEPS_H))
        self._render_editor(
            c, img, t, (x, y + _STEPS_H, w, h - _STEPS_H), "What does this button do?",
            "e.g. Power, Vol +, Mute",
        )
        self._hints(c, img, t, [("OK", "Save"), ("BACK", "Re-listen")])

    def _render_learn(self, c, img, t, body) -> None:
        x, y, w, h = body
        step = 1 if self._captured is not None else 0
        StepTracker(_LEARN_STEPS, step).render(c, img, (x, y, w, _STEPS_H))
        y += _STEPS_H
        small = _default_font(t.font_size_xs)
        if self._listening:
            RadarPulse(anim_phase(), color=t.accent, bg=t.bg, outward=False).render(
                c, img, (x, y, 64, 64))
            tx = x + 76
            c.text((tx, y + 2), "Listening...", font=_default_font(t.font_size_md), fill=WARNING)
            c.text((tx, y + 20), "Point your real remote at", font=small, fill=t.fg)
            c.text((tx, y + 32), "the device; press ONE button.", font=small, fill=t.fg)
            elapsed = time.monotonic() - self._listen_started
            left = max(0, int(_RECEIVE_TIMEOUT_S - elapsed + 0.999))
            ProgressBar(elapsed / _RECEIVE_TIMEOUT_S, color=WARNING).render(
                c, img, (tx, y + 50, w - 76, 8))
            c.text((tx, y + 60), f"{left}s left", font=small, fill=t.muted)
            self._hints(c, img, t, [("BACK", "Cancel")])
        elif self._captured is not None:
            data = self._captured["data"]
            PulseTrain(durations_of(data), color=t.accent).render(c, img, (x, y, w, 32))
            c.text((x, y + 36), clip(f"Remote: {self._remote}", 30),
                   font=_default_font(t.font_size_md), fill=t.fg)
            c.text((x, y + 52), signal_detail(data, self._captured["freq"]), font=small, fill=t.muted)
            draw_alert(img, (x, y + 70, x + w, y + 88),
                       "Got it! OK names the button.", draw=c, variant="success")
            self._hints(c, img, t, [("OK", "Name it"), ("TAB", "Re-listen"), ("BACK", "Cancel")])
        else:
            msg = "Nothing heard." if self._error == "nothing" else clip(f"Error: {self._error}", 34)
            draw_alert(img, (x, y, x + w, y + 18), msg, draw=c, variant="error")
            tips = (
                "Hold the real remote 5-10 cm from the",
                "device's IR window, press a button once,",
                "then press OK to try again.",
            ) if self._error == "nothing" else (
                "The IR receiver may be off or not wired.",
                "Check IR > Settings (receiver pin),",
                "then press OK to try again.",
            )
            for i, line in enumerate(tips):
                c.text((x, y + 26 + i * 14), line, font=small, fill=t.muted)
            self._hints(c, img, t, [("OK", "Retry"), ("BACK", "Cancel")])

    def _sent_recently(self) -> bool:
        return self._sent_at is not None and time.monotonic() - self._sent_at < _SENT_FLASH_S

    def _render_remote(self, c, img, t, body) -> None:
        x, y, w, h = body
        buttons = self._buttons()
        label = clip(self._remote, 16)
        bw = int(_default_font(t.font_size_xs).getlength(label)) + 8
        draw_badge(img, (img.width - bw - 4, 3, img.width - 4, HEADER_H - 3), label,
                   draw=c, variant="cyan")
        left_w = w * 11 // 20
        self._render_list(c, t, (x, y, left_w, h), [(b["name"], "") for b in buttons], self._sel)

        px, pw = x + left_w + 6, w - left_w - 6
        small = _default_font(t.font_size_xs)
        sending = self._sending
        RadarPulse(
            anim_phase(0.9) if sending else 0.0,
            color=t.accent if (sending or self._sent_recently()) else t.muted,
            bg=t.bg,
        ).render(c, img, (px + (pw - 56) // 2, y, 56, 56))
        if buttons:
            b = buttons[min(self._sel, len(buttons) - 1)]
            PulseTrain(durations_of(button_data(b)), color=t.accent).render(
                c, img, (px, y + 60, pw, 26))
            c.text((px, y + 90), clip(b["name"], 16), font=_default_font(t.font_size_sm), fill=t.fg)
        if self._error:
            draw_alert(img, (x, y + h - 18, x + w, y + h), clip(f"Send failed: {self._error}", 40),
                       draw=c, variant="error")
        elif sending:
            c.text((px, y + 106), "Sending...", font=small, fill=WARNING)
        elif self._sent_recently():
            c.text((px, y + 106), "Sent!", font=small, fill=SUCCESS)
        else:
            c.text((px, y + 106), "OK = send", font=small, fill=t.muted)
        if not buttons:
            draw_alert(img, (x, y, x + w, y + 18), "No buttons. Press TAB to teach one.",
                       draw=c, variant="info")
        self._hints(c, img, t, [
            ("OK", "Send"), ("TAB", "Learn"), ("F2", "Delete"), ("BACK", "Back"),
        ])

