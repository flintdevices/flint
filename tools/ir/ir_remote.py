"""IR Remote — universal remotes, saved remotes (.ir files) and learning new ones."""
from __future__ import annotations

import threading
import time
from functools import partial
from pathlib import Path
from typing import Any

from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import SUCCESS, WARNING
from flint.ui.key_hints import HINT_H, render_key_hints
from flint.ui.primitives import HEADER_H, draw_alert, draw_badge, draw_tool_header
from flint.ui.theme import Theme
from pixie.widgets import (
    ROW_H, ButtonPad, Modal, ProgressBar, PulseTrain, RadarPulse, StepTracker, draw_scrollbar,
)
from pixie.keys import KEY2
from pixie.widgets.string_editor import StringEditor
from tools.ir import _irdb, _universal as universal
from tools.ir._library import Library, clean_name
from tools.ir._parser import entry_to_code
from tools.ir._visuals import anim_phase, clip, durations_of, signal_detail

_PAD_X = 4
_PAD_Y = 4
_STEPS_H = 30
_LEARN_STEPS = ["Remote", "Listen", "Name", "Save"]
_SCROLL_W = 4                   # room kept for the list scrollbar
_DEL_KEYS = ("F2", KEY2)
_RECEIVE_TIMEOUT_S = 10.0
_SENT_FLASH_S = 1.2
_GAP_S = 0.205                  # pause between codes of a universal blast
_FAIL_LIMIT = 3                 # abort a blast after this many consecutive send errors

(_HOME, _UNI_LIST, _UNI_PAD, _BROWSE, _REMOTE, _NAME_REMOTE, _LEARN, _NAME_BUTTON,
 _DOWNLOAD) = (
    "home", "uni_list", "uni_pad", "browse", "remote", "name_remote", "learn", "name_button",
    "download",
)
_DL_STEPS = ["Download", "Unpack", "Done"]
_HOME_ROWS = ("Universal remotes", "Saved remotes", "Learn new remote")


def _describe(entry: dict[str, str]) -> str:
    if entry.get("type") == "parsed":
        return f"{entry.get('protocol', '?')}  addr {entry.get('address', '?').split()[0]}" \
               f"  cmd {entry.get('command', '?').split()[0]}"
    return "raw capture"


def _fit(font: Any, text: str, width: int) -> str:
    """Clip text so it fits `width` pixels in `font` (monospace)."""
    return clip(text, max(1, int(width // max(1.0, font.getlength("M")))))


@flint_tool
class IrRemoteTool:
    id = "ir_remote"
    name = "IR Remote"
    category = "IR"
    icon = ""  # fa-tv
    help_text = """# IR Remote
A remote control for TVs, projectors, ACs, fans, lights and more.

# Universal remotes
Pick a device type, then press a button. The device tries every known
code for it, one after another, until something in the room reacts.

# Saved remotes
Browse .ir files (Flipper format). Pick "Download database" (needs Wi-Fi) to
get thousands of ready-made remotes, or copy files to ~/.flint/ir. Open a
remote and press a button to send it.

# Learn new remote
Point a real remote at the device, press ONE button, name it, save it.
Repeat for the other buttons.

# Controls
Arrows   Move
OK       Open / send / confirm
TAB      Delete the selected remote (list)
TAB      Learn another button (inside a remote)
TAB      Listen again (after a capture)
F2       Delete the selected button (inside a remote)
A-Z      Jump to the next entry with that letter
BACK     Back / stop / exit
"""

    def __init__(self, library: Library | None = None) -> None:
        self._lib = library or Library()
        self._ctx: Any = None
        self._lock = threading.Lock()
        self._gen = 0                       # bumped to orphan a running worker
        self._screen = _HOME
        self._sel = 0                       # selection in the current list
        self._modal: Modal | None = None
        self._notice: str | None = None     # one-line error/info shown by the current screen
        self._notice_variant = "error"
        # universal
        self._cat: universal.Category | None = None
        self._pad = ButtonPad()
        self._blast: dict[str, Any] = {"state": "idle", "i": 0, "n": 0, "ok": 0, "data": b"",
                                       "name": ""}
        # library browsing / remote view
        self._rel: tuple[str, ...] = ()
        self._folders: list[str] = []
        self._files: list[str] = []
        self._dl: dict[str, Any] = {"state": "confirm", "stage": "", "done": 0, "total": None,
                                    "files": 0, "error": None}
        self._path: Path | None = None
        self._entries: list[dict[str, str]] = []
        # sending a single saved button
        self._sending = False
        self._sent_at: float | None = None
        self._sent_data = b""
        # learning
        self._remote_name = ""
        self._editor = StringEditor("")
        self._listening = False
        self._listen_started = 0.0
        self._captured: dict | None = None
        self._error: str | None = None

    # ------------------------------------------------------------------ #
    # Contract                                                            #
    # ------------------------------------------------------------------ #

    def init(self, ctx: Any) -> None:
        self._orphan()
        self._ctx = ctx
        self._screen = _HOME
        self._sel = 0
        self._modal = None
        self._notice = None
        self._blast = {"state": "idle", "i": 0, "n": 0, "ok": 0, "data": b"", "name": ""}
        self._listening = False
        self._sending = False
        self._sent_at = None
        self._captured = None
        self._error = None

    def deinit(self, ctx: Any) -> None:
        self._orphan()
        self._listening = False
        self._sending = False
        self._blast["state"] = "idle"

    def _orphan(self) -> int:
        with self._lock:
            self._gen += 1
            return self._gen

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
            _HOME: self._key_home, _UNI_LIST: self._key_uni_list, _UNI_PAD: self._key_uni_pad,
            _BROWSE: self._key_browse, _REMOTE: self._key_remote,
            _NAME_REMOTE: self._key_name_remote, _LEARN: self._key_learn,
            _NAME_BUTTON: self._key_name_button, _DOWNLOAD: self._key_download,
        }[self._screen]
        return handler(key)

    def _move(self, key: str, count: int) -> None:
        if count and key == "UP":
            self._sel = (self._sel - 1) % count
        elif count and key == "DOWN":
            self._sel = (self._sel + 1) % count
        elif count and key == "LEFT":
            self._sel = max(0, self._sel - 5)
        elif count and key == "RIGHT":
            self._sel = min(count - 1, self._sel + 5)

    def _goto(self, screen: str, sel: int = 0) -> None:
        self._screen, self._sel, self._notice = screen, sel, None
        self._notice_variant = "error"

    # --- home --------------------------------------------------------------

    def _key_home(self, key: str) -> str | None:
        if key in ("UP", "DOWN"):
            self._move(key, len(_HOME_ROWS))
        elif key == "OK":
            if self._sel == 0:
                self._goto(_UNI_LIST)
            elif self._sel == 1:
                self._rel = ()
                self._open_dir()
                self._goto(_BROWSE)
            else:
                self._editor = StringEditor("")
                self._goto(_NAME_REMOTE)
        elif key == "BACK":
            return "BACK"
        return None

    # --- universal ---------------------------------------------------------

    def _key_uni_list(self, key: str) -> str | None:
        n = len(universal.CATEGORIES)
        if key in ("UP", "DOWN", "LEFT", "RIGHT"):
            self._move(key, n)
        elif key == "OK":
            self._cat = universal.CATEGORIES[self._sel]
            self._pad = ButtonPad(list(self._cat.buttons), title=self._cat.title)
            self._blast = {"state": "idle", "i": 0, "n": 0, "ok": 0, "data": b"", "name": ""}
            self._goto(_UNI_PAD)
        elif key == "BACK":
            self._goto(_HOME)
        return None

    def _key_uni_pad(self, key: str) -> str | None:
        running = self._blast["state"] == "running"
        if key == "BACK":
            if running:
                self._orphan()
                self._blast["state"] = "stopped"
            else:
                self._goto(_UNI_LIST, universal.CATEGORIES.index(self._cat) if self._cat else 0)
        elif running:
            if key in ("OK", "TAB"):
                self._orphan()
                self._blast["state"] = "stopped"
        elif key in ("UP", "DOWN", "LEFT", "RIGHT"):
            self._pad.move(key)
        elif key == "OK" and self._cat is not None and self._pad.focus:
            self._start_blast(self._cat, self._pad.focus)
        return None

    def _start_blast(self, cat: universal.Category, record: str) -> None:
        codes = universal.codes_for(cat, record)
        if not codes:
            self._blast = {"state": "empty", "i": 0, "n": 0, "ok": 0, "data": b"", "name": record}
            return
        gen = self._orphan()
        self._blast = {"state": "running", "i": 0, "n": len(codes), "ok": 0,
                       "data": codes[0]["data"], "name": record, "error": None}
        self._pad.active = record
        threading.Thread(target=self._blast_worker, args=(gen, codes), daemon=True).start()

    def _blast_worker(self, gen: int, codes: list[dict]) -> None:
        fails = 0
        for i, code in enumerate(codes):
            with self._lock:
                if gen != self._gen:
                    return
                self._blast["i"], self._blast["data"] = i, code["data"]
            try:
                if not self._transmit(code, gen):
                    return
                fails = 0
                with self._lock:
                    if gen == self._gen:
                        self._blast["ok"] += 1
            except Exception as exc:  # noqa: BLE001 — shown on screen
                fails += 1
                with self._lock:
                    if gen == self._gen:
                        self._blast["error"] = str(exc) or type(exc).__name__
                if fails >= _FAIL_LIMIT:
                    with self._lock:
                        if gen == self._gen:
                            self._blast["state"] = "error"
                    return
            if not self._sleep(gen, _GAP_S):
                return
        with self._lock:
            if gen == self._gen:
                self._blast["state"] = "done" if self._blast["ok"] else "error"

    def _sleep(self, gen: int, seconds: float) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if gen != self._gen:
                return False
            time.sleep(0.02)
        return gen == self._gen

    def _transmit(self, code: dict, gen: int) -> bool:
        """Send one code; long-gap raw captures go out in parts. False if orphaned."""
        for data, gap_us in code.get("parts") or [(code["data"], 0)]:
            self._ctx.hal.ir_send(data, code["freq"], code.get("duty"))
            if gap_us and not self._sleep(gen, gap_us / 1_000_000):
                return False
        return gen == self._gen

    # --- saved remotes: browsing ------------------------------------------

    def _open_dir(self) -> None:
        self._folders, self._files = self._lib.listing(self._rel)

    def _off(self) -> int:
        """Rows before the folders: the database action row, shown at the root only."""
        return 0 if self._rel else 1

    def _browse_rows(self) -> list[str]:
        action = [] if self._rel else [
            "Update database" if self._lib.has_database() else "Download database"]
        return action + [f"{f}/" for f in self._folders] + self._files

    def _key_browse(self, key: str) -> str | None:
        rows = self._browse_rows()
        off, nf = self._off(), len(self._folders)
        if key in ("UP", "DOWN", "LEFT", "RIGHT"):
            self._move(key, len(rows))
        elif len(key) == 1 and key.isalpha() and rows:      # jump to next entry starting with it
            order = list(range(self._sel + 1, len(rows))) + list(range(0, self._sel + 1))
            self._sel = next((i for i in order if rows[i].lower().startswith(key.lower())), self._sel)
        elif key == "OK" and rows:
            if self._sel < off:
                self._dl = {"state": "confirm", "stage": "", "done": 0, "total": None,
                            "files": 0, "error": None}
                self._goto(_DOWNLOAD)
            elif self._sel < off + nf:
                self._rel += (self._folders[self._sel - off],)
                self._open_dir()
                self._sel = 0
            else:
                path = self._lib.resolve(self._rel, self._files[self._sel - off - nf])
                if path is not None:
                    self._open_remote(path)
        elif key in ("TAB", *_DEL_KEYS) and rows and self._sel >= off + nf:
            name = self._files[self._sel - off - nf]
            path = self._lib.resolve(self._rel, name)
            if path is not None and self._lib.is_user_file(path):
                self._modal = Modal("Delete remote?", clip(name, 24),
                                    on_result=partial(self._do_delete_remote, path=path))
            else:
                self._notice = "Downloaded remotes can't be deleted."
        elif key == "BACK":
            if self._rel:
                prev = self._rel[-1]
                self._rel = self._rel[:-1]
                self._open_dir()
                self._sel = self._off() + (self._folders.index(prev) if prev in self._folders else 0)
            else:
                self._goto(_HOME, 1)
        return None

    def _do_delete_remote(self, yes: bool, *, path: Path) -> None:
        if yes:
            self._lib.delete_remote(path)
            self._open_dir()
            self._sel = min(self._sel, max(0, len(self._browse_rows()) - 1))

    # --- saved remotes: database download ---------------------------------

    def _key_download(self, key: str) -> str | None:
        state = self._dl["state"]
        if key == "BACK":
            self._orphan()
            if state in ("running",):
                self._dl["state"] = "confirm"
                return None
            self._rel = ()
            self._open_dir()
            self._goto(_BROWSE)
        elif key == "OK" and state in ("confirm", "error"):
            gen = self._orphan()
            self._dl = {"state": "running", "stage": "download", "done": 0, "total": None,
                        "files": 0, "error": None}
            threading.Thread(target=self._download_worker, args=(gen,), daemon=True).start()
        elif key == "OK" and state == "done":
            self._rel = ()
            self._open_dir()
            self._goto(_BROWSE, 1)
        return None

    def _download_worker(self, gen: int) -> None:
        def progress(stage: str, done: int, total: int | None) -> None:
            with self._lock:
                if gen == self._gen:
                    self._dl.update(stage=stage, done=done, total=total)

        try:
            count = _irdb.download_database(
                self._lib.db_dir, progress, should_stop=lambda: gen != self._gen)
            result: dict[str, Any] = {"state": "done", "files": count}
        except _irdb.Cancelled:
            return
        except _irdb.DownloadError as exc:
            result = {"state": "error", "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 — never leave the screen stuck on "running"
            result = {"state": "error", "error": str(exc) or type(exc).__name__}
        with self._lock:
            if gen == self._gen:
                self._dl.update(result)

    # --- saved remotes: one remote ----------------------------------------

    def _open_remote(self, path: Path) -> None:
        self._path = path
        self._entries = self._lib.entries(path)
        self._sent_at, self._sending = None, False
        self._goto(_REMOTE)

    def _key_remote(self, key: str) -> str | None:
        if key in ("UP", "DOWN", "LEFT", "RIGHT"):
            self._move(key, len(self._entries))
        elif key == "OK" and self._entries and not self._sending:
            self._send_entry(self._entries[self._sel])
        elif key == "TAB" and self._path is not None and self._lib.is_user_file(self._path):
            self._remote_name = self._path.stem
            self._begin_listen()
        elif key in _DEL_KEYS and self._entries and self._path is not None:
            if self._lib.is_user_file(self._path):
                name = self._entries[self._sel]["name"]
                self._modal = Modal("Delete button?", clip(name, 24),
                                    on_result=partial(self._do_delete_button, name=name))
            else:
                self._notice = "Downloaded remotes can't be edited."
        elif key == "BACK":
            self._orphan()
            self._sending = False
            self._open_dir()
            name = self._path.name if self._path else ""
            self._goto(_BROWSE, self._off() + len(self._folders)
                       + (self._files.index(name) if name in self._files else 0))
        return None

    def _do_delete_button(self, yes: bool, *, name: str) -> None:
        if yes and self._path is not None:
            self._lib.delete_button(self._path, name)
            if self._path.exists():
                self._entries = self._lib.entries(self._path)
                self._sel = min(self._sel, len(self._entries) - 1)
            else:
                self._open_dir()
                self._goto(_BROWSE)

    def _send_entry(self, entry: dict[str, str]) -> None:
        code = entry_to_code(entry)
        if code is None:
            self._notice = "Unsupported signal type in this file."
            return
        gen = self._orphan()
        self._sending, self._notice, self._sent_at = True, None, None
        self._sent_data = code["data"]
        threading.Thread(target=self._send_worker, args=(gen, code), daemon=True).start()

    def _send_worker(self, gen: int, code: dict) -> None:
        error = None
        try:
            self._transmit(code, gen)
        except Exception as exc:  # noqa: BLE001
            error = str(exc) or type(exc).__name__
        with self._lock:
            if gen != self._gen:
                return
            self._sending = False
            self._notice = f"Send failed: {error}" if error else None
            self._sent_at = None if error else time.monotonic()

    # --- learning ----------------------------------------------------------

    def _key_name_remote(self, key: str) -> str | None:
        result = self._editor.on_key(key)
        if result is True:
            name = clean_name(self._editor.value)
            if name:
                self._remote_name = name
                self._begin_listen()
        elif result is False:
            self._goto(_HOME, 2)
        return None

    def _begin_listen(self) -> None:
        self._captured, self._error = None, None
        gen = self._orphan()
        self._listen_started = time.monotonic()
        self._listening = True
        self._goto(_LEARN)
        threading.Thread(target=self._listen_worker, args=(gen,), daemon=True).start()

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
            self._captured, self._error, self._listening = captured, error, False

    def _key_learn(self, key: str) -> str | None:
        if key == "BACK":
            self._orphan()
            self._listening = False
            path = self._lib.remote_path(self._remote_name) if self._remote_name else None
            if path is not None and path.exists():
                self._rel = ()
                self._open_remote(path)
            else:
                self._goto(_HOME, 2)
        elif key in ("OK", "TAB") and not self._listening:
            if self._captured is not None and key == "OK":
                count = len(self._lib.entries(self._lib.remote_path(self._remote_name))) \
                    if self._lib.remote_path(self._remote_name).exists() else 0
                self._editor = StringEditor(f"Button {count + 1}")
                self._goto(_NAME_BUTTON)
            else:
                self._begin_listen()
        return None

    def _key_name_button(self, key: str) -> str | None:
        result = self._editor.on_key(key)
        if result is True and self._captured:
            name = clean_name(self._editor.value)
            if name:
                try:
                    path = self._lib.save_button(
                        self._remote_name, name, self._captured["freq"], self._captured["data"])
                except (OSError, ValueError) as exc:
                    self._notice = f"Could not save: {exc}"
                    return None
                self._captured = None
                self._rel = ()                 # learned files live at the user root
                self._open_remote(path)
                self._sel = next((i for i, e in enumerate(self._entries) if e["name"] == name), 0)
                self._notice, self._notice_variant = f"Saved: {name}. TAB learns another.", "success"
        elif result is False:
            self._goto(_LEARN)
        return None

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
            _HOME: self._render_home, _UNI_LIST: self._render_uni_list,
            _UNI_PAD: self._render_uni_pad, _BROWSE: self._render_browse,
            _REMOTE: self._render_remote, _NAME_REMOTE: self._render_name_remote,
            _LEARN: self._render_learn, _NAME_BUTTON: self._render_name_button,
            _DOWNLOAD: self._render_download,
        }[self._screen](c, img, t, body)
        if self._modal is not None and self._modal.active:
            self._modal.render(c, img)

    def _hints(self, c, img, t, hints) -> None:
        render_key_hints(c, img, hints=hints, text_color=t.muted)

    def _render_list(self, c, t, body, rows: list[tuple[str, str]], sel: int) -> None:
        x, y, w, h = body
        font, xs = _default_font(t.font_size_sm), _default_font(t.font_size_xs)
        visible = max(1, h // (ROW_H + 2))
        start = max(0, min(sel - visible // 2, len(rows) - visible))
        scroll = len(rows) > visible
        if scroll:                      # position in long lists (IRDB has thousands)
            draw_scrollbar(c, x=x + w - 2, y_top=y, height=visible * (ROW_H + 2) - 2,
                           total=len(rows), visible=visible, offset=start,
                           accent=t.accent, track=t.muted)
            w -= _SCROLL_W
        for i, (label, tag) in enumerate(rows[start:start + visible]):
            ry = y + i * (ROW_H + 2)
            active = start + i == sel
            if active:
                c.rectangle([(x, ry), (x + w - 1, ry + ROW_H)], outline=t.accent)
            tag_w = int(xs.getlength(tag)) + 8 if tag else 0
            c.text((x + 4, ry + 2), _fit(font, label, w - 8 - tag_w), font=font,
                   fill=t.accent if active else t.fg)
            if tag:
                c.text((x + w - 4 - int(xs.getlength(tag)), ry + 3), tag, font=xs, fill=t.muted)

    def _notice_bar(self, c, img, t, body, variant: str | None = None) -> None:
        x, y, w, h = body
        if self._notice:
            font = _default_font(t.font_size_sm)
            draw_alert(img, (x, y + h - 18, x + w, y + h), _fit(font, self._notice, w - 8),
                       draw=c, variant=variant or self._notice_variant)

    # --- home / universal list --------------------------------------------

    def _render_home(self, c, img, t, body) -> None:
        saved = "browse" if self._lib.has_database() else "get DB"
        tags = (f"{len(universal.CATEGORIES)} types", saved, "")
        self._render_list(c, t, body, list(zip(_HOME_ROWS, tags)), self._sel)
        x, y, w, h = body
        blurbs = ("Try every known code for a device type",
                  "Open .ir files, learned or from a database",
                  "Teach a button from your real remote")
        c.text((x + 4, y + 3 * (ROW_H + 2) + 6), blurbs[self._sel],
               font=_default_font(t.font_size_xs), fill=t.muted)
        self._hints(c, img, t, [("OK", "Open"), ("BACK", "Exit")])

    def _render_uni_list(self, c, img, t, body) -> None:
        rows = [(cat.title, "") for cat in universal.CATEGORIES]
        self._render_list(c, t, body, rows, self._sel)
        self._hints(c, img, t, [("OK", "Open"), ("BACK", "Back")])

    # --- universal pad -----------------------------------------------------

    def _render_uni_pad(self, c, img, t, body) -> None:
        x, y, w, h = body
        b = self._blast
        pad_w = 150
        self._pad.render(c, img, (x, y, pad_w, h), accent=t.accent)
        px, pw = x + pad_w + 8, w - pad_w - 8
        small = _default_font(t.font_size_xs)
        sm = _default_font(t.font_size_sm)
        running = b["state"] == "running"
        RadarPulse(anim_phase(0.9) if running else 0.0, color=t.accent if running else t.muted,
                   bg=t.bg).render(c, img, (px, y, 48, 48))
        tx = px + 54
        if running:
            c.text((tx, y + 2), "Trying codes", font=sm, fill=WARNING)
            c.text((tx, y + 18), f"{b['i'] + 1} of {b['n']}", font=small, fill=t.fg)
            ProgressBar(b["i"] / max(b["n"], 1), color=t.accent).render(
                c, img, (px, y + 54, pw, 8))
            PulseTrain(durations_of(b["data"]), color=t.accent).render(
                c, img, (px, y + 68, pw, 24))
            c.text((px, y + 96), "Watch the device.", font=small, fill=t.muted)
            c.text((px, y + 108), "OK or BACK stops.", font=small, fill=t.muted)
        elif b["state"] in ("done", "stopped"):
            # Alert holds the short headline; the next step goes on its own line below
            # so it is never cut at the screen edge (the panel is only ~150 px wide).
            if b["state"] == "done":
                c.text((tx, y + 2), "Finished", font=sm, fill=SUCCESS)
                c.text((tx, y + 18), _fit(small, f"{b['ok']} codes sent", pw - 54),
                       font=small, fill=t.fg)
                msg, variant, nxt = "Did it react?", "success", "No? OK tries again."
            else:
                c.text((tx, y + 2), "Stopped", font=sm, fill=WARNING)
                c.text((tx, y + 18), _fit(small, f"code {b['i'] + 1}/{b['n']}", pw - 54),
                       font=small, fill=t.fg)
                msg, variant, nxt = "Maybe that one!", "warning", "OK tries all again."
            draw_alert(img, (px, y + 56, px + pw, y + 74), msg, draw=c, variant=variant)
            c.text((px, y + 80), _fit(small, nxt, pw), font=small, fill=t.muted)
        elif b["state"] == "error":
            draw_alert(img, (px, y + 56, px + pw, y + 74), "Send failed.", draw=c, variant="error")
            c.text((px, y + 80), _fit(small, str(b.get("error")), pw), font=small, fill=t.fg)
            c.text((px, y + 92), "Check IR > Settings", font=small, fill=t.muted)
        elif b["state"] == "empty":
            draw_alert(img, (px, y + 56, px + pw, y + 74), "No codes here.",
                       draw=c, variant="warning")
            c.text((px, y + 80), "Try another button.", font=small, fill=t.muted)
        else:
            foc = self._pad.focused
            if foc is not None and self._cat is not None:
                n = universal.code_count(self._cat, foc.key)
                c.text((tx, y + 2), foc.label, font=sm, fill=t.fg)
                c.text((tx, y + 18), f"{n} codes", font=small, fill=t.muted)
            c.text((px, y + 56), "Point at the device,", font=small, fill=t.fg)
            c.text((px, y + 68), "then press OK. Every", font=small, fill=t.muted)
            c.text((px, y + 80), "known code is tried.", font=small, fill=t.muted)
        self._hints(c, img, t, [("OK", "Stop" if running else "Send"),
                                ("BACK", "Stop" if running else "Back")])

    # --- saved remotes -----------------------------------------------------

    def _render_browse(self, c, img, t, body) -> None:
        x, y, w, h = body
        rows = [(r, "") for r in self._browse_rows()]
        rows = [(n[:-3] if n.endswith(".ir") else n, tag) for n, tag in rows]
        label = clip("/".join(self._rel) or "Saved remotes", 18)
        bw = int(_default_font(t.font_size_xs).getlength(label)) + 8
        draw_badge(img, (img.width - bw - 4, 3, img.width - 4, HEADER_H - 3), label,
                   draw=c, variant="cyan")
        top = 0
        if not self._rel and len(rows) == 1:           # only the download row: nothing saved yet
            draw_alert(img, (x, y, x + w, y + 18), "No remotes yet.", draw=c, variant="info")
            small = _default_font(t.font_size_xs)
            c.text((x, y + 70), "Download thousands of ready-made", font=small, fill=t.muted)
            c.text((x, y + 82), "remotes, or learn your own. Files", font=small, fill=t.muted)
            c.text((x, y + 94), "live in ~/.flint/ir (Flipper .ir).", font=small, fill=t.muted)
            top = 22
        elif self._rel and not rows:
            draw_alert(img, (x, y, x + w, y + 18), "This folder is empty.", draw=c, variant="info")
            top = 22
        if rows:
            lh = h - top - (18 if self._notice else 0)
            self._render_list(c, t, (x, y + top, w, min(lh, 2 * (ROW_H + 2)) if top else lh),
                              rows, self._sel)
        self._notice_bar(c, img, t, body, "warning")
        # ≤ 3 hints: ToolScreen adds F1 Help as the 4th slot. A-Z jump lives in help_text.
        self._hints(c, img, t, [("OK", "Open"), ("TAB", "Delete"), ("BACK", "Back")])

    def _render_download(self, c, img, t, body) -> None:
        x, y, w, h = body
        d = self._dl
        small = _default_font(t.font_size_xs)
        step = {"confirm": 0, "error": 0, "done": 3}.get(
            d["state"], 1 if d["stage"] == "unpack" else 0)
        StepTracker(_DL_STEPS, step).render(c, img, (x, y, w, _STEPS_H))
        y += _STEPS_H
        if d["state"] == "confirm":
            draw_alert(img, (x, y, x + w, y + 18), "Needs Wi-Fi. ~18 MB download.",
                       draw=c, variant="info")
            c.text((x, y + 26), "Gets thousands of ready-made remotes", font=small, fill=t.fg)
            c.text((x, y + 38), "(Flipper-IRDB, CC0) from GitHub and", font=small, fill=t.muted)
            c.text((x, y + 50), "saves them in ~/.flint/ir/IRDB", font=small, fill=t.muted)
            c.text((x, y + 62), "(about 100 MB of storage).", font=small, fill=t.muted)
            self._hints(c, img, t, [("OK", "Download"), ("BACK", "Cancel")])
        elif d["state"] == "running":
            RadarPulse(anim_phase(), color=t.accent, bg=t.bg, outward=False).render(
                c, img, (x, y, 56, 56))
            tx = x + 68
            unpack = d["stage"] == "unpack"
            c.text((tx, y + 2), "Unpacking..." if unpack else "Downloading...",
                   font=_default_font(t.font_size_md), fill=WARNING)
            if unpack:
                c.text((tx, y + 22), f"{d['done']} remotes", font=small, fill=t.fg)
                frac = (anim_phase(1.6) if d["done"] == 0 else min(1.0, d["done"] / 9000))
            else:
                mb = d["done"] / 1_000_000
                tot = d["total"]
                c.text((tx, y + 22), f"{mb:.1f} MB" + (f" of {tot / 1_000_000:.1f}" if tot else ""),
                       font=small, fill=t.fg)
                frac = d["done"] / tot if tot else anim_phase(1.6)
            ProgressBar(frac, color=t.accent).render(c, img, (tx, y + 40, w - 68, 8))
            self._hints(c, img, t, [("BACK", "Cancel")])
        elif d["state"] == "done":
            draw_alert(img, (x, y, x + w, y + 18), f"Done! {d['files']} remotes saved.",
                       draw=c, variant="success")
            c.text((x, y + 26), "Open Saved remotes > IRDB and pick", font=small, fill=t.fg)
            c.text((x, y + 38), "your device's brand, then the model.", font=small, fill=t.muted)
            self._hints(c, img, t, [("OK", "Browse"), ("BACK", "Back")])
        else:
            draw_alert(img, (x, y, x + w, y + 18), clip(str(d["error"]), 40),
                       draw=c, variant="error")
            tips = ("Check the Wi-Fi connection (the device",
                    "must reach github.com), then press OK.",
                    "Or copy .ir files to ~/.flint/ir.")
            for i, line in enumerate(tips):
                c.text((x, y + 26 + i * 12), line, font=small, fill=t.muted)
            self._hints(c, img, t, [("OK", "Retry"), ("BACK", "Back")])

    def _sent_recently(self) -> bool:
        return self._sent_at is not None and time.monotonic() - self._sent_at < _SENT_FLASH_S

    def _render_remote(self, c, img, t, body) -> None:
        x, y, w, h = body
        entries = self._entries
        label = clip(self._path.stem if self._path else "", 16)
        bw = int(_default_font(t.font_size_xs).getlength(label)) + 8
        draw_badge(img, (img.width - bw - 4, 3, img.width - 4, HEADER_H - 3), label,
                   draw=c, variant="cyan")
        left_w = w * 11 // 20
        self._render_list(c, t, (x, y, left_w, h - (18 if self._notice else 0)),
                          [(e["name"], "") for e in entries], self._sel)
        px, pw = x + left_w + 6, w - left_w - 6
        small = _default_font(t.font_size_xs)
        RadarPulse(
            anim_phase(0.9) if self._sending else 0.0,
            color=t.accent if (self._sending or self._sent_recently()) else t.muted, bg=t.bg,
        ).render(c, img, (px + (pw - 52) // 2, y, 52, 52))
        sm = _default_font(t.font_size_sm)
        if entries:
            e = entries[min(self._sel, len(entries) - 1)]
            code = entry_to_code(e)
            if code is not None:
                PulseTrain(durations_of(code["data"]), color=t.accent).render(
                    c, img, (px, y + 56, pw, 24))
            c.text((px, y + 84), _fit(sm, e["name"], pw), font=sm, fill=t.fg)
            if not self._notice:        # the notice bar covers the bottom of the panel
                c.text((px, y + 98), _fit(small, _describe(e), pw), font=small, fill=t.muted)
        else:
            draw_alert(img, (x, y, x + w, y + 18), "Empty remote. TAB to learn.",
                       draw=c, variant="info")
        if not self._notice:
            if self._sending:
                c.text((px, y + 110), "Sending...", font=small, fill=WARNING)
            elif self._sent_recently():
                c.text((px, y + 110), "Sent!", font=small, fill=SUCCESS)
        self._notice_bar(c, img, t, body)
        user = self._path is not None and self._lib.is_user_file(self._path)
        # ≤ 3 hints: ToolScreen adds F1 Help as the 4th slot. F2 Delete lives in help_text.
        hints = [("OK", "Send")] + ([("TAB", "Learn")] if user else []) + [("BACK", "Back")]
        self._hints(c, img, t, hints)

    # --- learning ----------------------------------------------------------

    def _render_editor(self, c, img, t, body, prompt: str, hints: tuple[str, ...]) -> None:
        x, y, w, h = body
        xs = _default_font(t.font_size_xs)
        c.text((x, y + 2), prompt, font=_default_font(t.font_size_sm), fill=t.fg)
        c.rectangle([(x, y + 22), (x + w - 1, y + 44)], outline=t.accent)
        c.text((x + 6, y + 27), self._editor.display, font=_default_font(t.font_size_md), fill=t.fg)
        for i, line in enumerate(hints):
            c.text((x, y + 52 + i * 12), _fit(xs, line, w), font=xs, fill=t.muted)
        self._notice_bar(c, img, t, body)

    def _render_name_remote(self, c, img, t, body) -> None:
        x, y, w, h = body
        StepTracker(_LEARN_STEPS, 0).render(c, img, (x, y, w, _STEPS_H))
        self._render_editor(c, img, t, (x, y + _STEPS_H, w, h - _STEPS_H), "Name this remote",
                            ("e.g. Living room TV.", "Type, or UP/DOWN to pick letters."))
        self._hints(c, img, t, [("OK", "Next"), ("BACK", "Cancel")])

    def _render_name_button(self, c, img, t, body) -> None:
        x, y, w, h = body
        StepTracker(_LEARN_STEPS, 2).render(c, img, (x, y, w, _STEPS_H))
        self._render_editor(c, img, t, (x, y + _STEPS_H, w, h - _STEPS_H),
                            "What does this button do?", ("e.g. Power, Vol +, Mute",))
        self._hints(c, img, t, [("OK", "Save"), ("BACK", "Re-listen")])

    def _render_learn(self, c, img, t, body) -> None:
        x, y, w, h = body
        StepTracker(_LEARN_STEPS, 2 if self._captured is not None else 1).render(
            c, img, (x, y, w, _STEPS_H))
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
            c.text((x, y + 36), clip(f"Remote: {self._remote_name}", 30),
                   font=_default_font(t.font_size_md), fill=t.fg)
            c.text((x, y + 52), signal_detail(data, self._captured["freq"]), font=small, fill=t.muted)
            # Re-listen (TAB) is announced in the alert, not the footer: 3 tool hints + the
            # injected F1 Help squeeze "TAB Re-listen" past its slot.
            draw_alert(img, (x, y + 70, x + w, y + 88), "Got it! OK names it, TAB retries.",
                       draw=c, variant="success")
            self._hints(c, img, t, [("OK", "Name it"), ("BACK", "Cancel")])
        else:
            msg = "Nothing heard." if self._error == "nothing" else clip(f"Error: {self._error}", 34)
            draw_alert(img, (x, y, x + w, y + 18), msg, draw=c, variant="error")
            tips = ("Hold the real remote 5-10 cm from the", "device's IR window, press a button once,",
                    "then press OK to try again.") if self._error == "nothing" else (
                    "The IR receiver may be off or not wired.", "Check IR > Settings (receiver pin),",
                    "then press OK to try again.")
            for i, line in enumerate(tips):
                c.text((x, y + 26 + i * 14), line, font=small, fill=t.muted)
            self._hints(c, img, t, [("OK", "Retry"), ("BACK", "Cancel")])
