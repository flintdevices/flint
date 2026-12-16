"""IR Remote — universal remotes, saved remotes (.ir files) and learning new ones."""
from __future__ import annotations

import threading
import time
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any, Callable

from flint.core.i18n import N_, ntr, tr
from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import SUCCESS, WARNING
from flint.ui.key_hints import ACTION_BAR_H, HINT_H, render_action_bar, render_key_hints
from flint.ui.primitives import HEADER_H, draw_alert, draw_badge, draw_tool_header
from flint.ui.theme import Theme
from pixie.screens.file_browser_screen import FileBrowserScreen
from pixie.screens.list_menu_screen import ListItem, ListMenuScreen
from pixie.widgets import (
    ROW_H, ButtonPad, Modal, ProgressBar, PulseTrain, RadarPulse, StepTracker, draw_scrollbar,
)
from pixie.keys import KEY1, KEY2, KEY3, KEY4, KEY5
from pixie.widgets.string_editor import StringEditor
from tools.ir import _irdb, _universal as universal
from tools.ir._library import Library, clean_name
from tools.ir._parser import entry_to_code
from tools.ir._visuals import anim_phase, clip, durations_of, signal_detail

_PAD_X = 4
_PAD_Y = 4
_STEPS_H = 30
_LEARN_STEPS = [N_("Remote"), N_("Listen"), N_("Name"), N_("Save")]
_SCROLL_W = 4                   # room kept for the list scrollbar
_SLOT_KEYS = (KEY1, KEY2, KEY3, KEY4, KEY5)   # number keys 4–8 (ADR-0022)
_RECEIVE_TIMEOUT_S = 10.0
_SENT_FLASH_S = 1.2
_GAP_S = 0.205                  # pause between codes of a universal blast
_FAIL_LIMIT = 3                 # abort a blast after this many consecutive send errors

(_HOME, _UNI_LIST, _UNI_PAD, _BROWSE, _REMOTE, _NAME_REMOTE, _LEARN, _NAME_BUTTON,
 _DOWNLOAD) = (
    "home", "uni_list", "uni_pad", "browse", "remote", "name_remote", "learn", "name_button",
    "download",
)
_DL_STEPS = [N_("Download"), N_("Unpack"), N_("Done")]
_HOME_ROWS = (N_("Universal remotes"), N_("Saved remotes"), N_("Learn new remote"))
_HOME_BLURBS = (
    N_("Try every known code for a device type"),
    N_("Open .ir files, learned or from a database"),
    N_("Teach a button from your real remote"),
)


def _describe(entry: dict[str, str]) -> str:
    if entry.get("type") == "parsed":
        return f"{entry.get('protocol', '?')}  addr {entry.get('address', '?').split()[0]}" \
               f"  cmd {entry.get('command', '?').split()[0]}"
    return tr("raw capture")


def _fit(font: Any, text: str, width: int) -> str:
    """Clip text so it fits `width` pixels in `font` (monospace)."""
    return clip(text, max(1, int(width // max(1.0, font.getlength("M")))))


@flint_tool
class IrRemoteTool:
    id = "ir_remote"
    name = N_("IR Remote")
    category = N_("IR")
    icon = ""  # fa-tv
    help_text = N_("""# IR Remote
A remote control for TVs, projectors, ACs, fans, lights and more.

# Universal remotes
Pick a device type, then press a button (OK or 4). The device tries
every known code for it, one after another, until something in the
room reacts. OK or 4 pauses a running blast; while paused, ◄/► steps
through the codes one at a time, OK or 5 sends just the focused one,
and 4 resumes the blast from there — useful for zeroing in on the
exact code once you've seen the device react.

# Saved remotes
Browse .ir files (Flipper format). Press 4 (Get DB) at the top (needs
Wi-Fi) to get thousands of ready-made remotes, or copy files to ~/.flint/ir. Open a
remote and press a button to send it.

# Learn new remote
Point a real remote at the device, press ONE button, name it, save it.
Repeat for the other buttons.

# Controls
Arrows   Move
OK       Open / send / confirm
4…8      The actions shown in the footer:
         Download/Update the database, Delete a remote (list)
         Learn another button, Delete a button (your remotes)
         Retry listening (after a capture)
ESC      Back / cancel
h        This help
A-Z      Jump to the next entry with that letter
ESC      Back / stop / exit
""")

    def __init__(self, library: Library | None = None) -> None:
        self._lib = library or Library()
        self._ctx: Any = None
        self._lock = threading.Lock()
        self._gen = 0                       # bumped to orphan a running worker
        self._screen = _HOME
        self._sel = 0                       # selection in the current list
        self._home_items = [ListItem(label=tr(label), sublabel=tr(blurb))
                            for label, blurb in zip(_HOME_ROWS, _HOME_BLURBS)]
        self._home_menu = ListMenuScreen(
            items=self._home_items, on_select=self._home_select, module_name=tr("IR Remote"))
        self._modal: Modal | None = None
        self._notice: str | None = None     # one-line error/info shown by the current screen
        self._notice_variant = "error"
        # universal
        self._uni_menu = ListMenuScreen(
            items=[ListItem(label=tr(cat.title), sublabel=tr(cat.blurb))
                   for cat in universal.CATEGORIES],
            on_select=self._uni_select, module_name=tr("IR Remote"))
        self._cat: universal.Category | None = None
        self._pad = ButtonPad()
        self._blast: dict[str, Any] = {"state": "idle", "i": 0, "n": 0, "ok": 0, "data": b"",
                                       "name": ""}
        # library browsing / remote view
        self._browse_screen = FileBrowserScreen(
            root=self._lib.user_root, on_select=self._open_remote, mode="file",
            filter=".ir", title=tr("Saved remotes"), bounded=True)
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

    def is_text_editing(self, ctx: Any) -> bool:
        """True while a text field has focus, so the input filter leaves
        f/x/z/c, 4–8 and h as typed characters (ADR-0022)."""
        return self._screen in (_NAME_REMOTE, _NAME_BUTTON)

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
        self._home_menu.select(self._sel)
        result = self._home_menu.on_key(key)
        if self._screen == _HOME:            # OK may have left Home; _sel is now
            self._sel = self._home_menu.index  # the new screen's own selection
        return result

    def _home_select(self, i: int) -> None:
        self._sel = i
        if i == 0:
            self._goto(_UNI_LIST)
        elif i == 1:
            self._browse_screen.open_path(self._lib.user_root)
            self._goto(_BROWSE)
        else:
            self._editor = StringEditor("")
            self._goto(_NAME_REMOTE)

    # --- universal ---------------------------------------------------------

    def _key_uni_list(self, key: str) -> str | None:
        self._uni_menu.select(self._sel)
        result = self._uni_menu.on_key(key)
        if result == "BACK":
            self._goto(_HOME)
            return None
        if self._screen == _UNI_LIST:            # same handoff as _key_home
            self._sel = self._uni_menu.index
        return result

    def _uni_select(self, i: int) -> None:
        self._cat = universal.CATEGORIES[i]
        buttons = [replace(button, label=tr(button.label)) for button in self._cat.buttons]
        self._pad = ButtonPad(buttons, title=tr(self._cat.title))
        self._blast = {"state": "idle", "i": 0, "n": 0, "ok": 0, "data": b"", "name": ""}
        self._goto(_UNI_PAD)

    def _key_uni_pad(self, key: str) -> str | None:
        state = self._blast["state"]
        if key == "BACK":
            if state in ("running", "paused"):
                self._orphan()
                self._blast["state"] = "stopped"
            else:
                self._goto(_UNI_LIST, universal.CATEGORIES.index(self._cat) if self._cat else 0)
        elif state == "running":
            if key in ("OK", KEY1):   # KEY1 mirrors OK so the action bar can show it
                with self._lock:
                    self._blast["focus"] = self._blast["i"]
                    self._blast["state"] = "paused"
        elif state == "paused":
            if key in ("OK", KEY2):   # KEY2 mirrors OK so the action bar can show it
                self._send_blast_focus()
            elif key in ("LEFT", "RIGHT"):
                self._move_blast_focus(key)
            elif key == KEY1:
                with self._lock:
                    self._blast["i"] = self._blast["focus"]
                    self._blast["state"] = "running"
        elif key in ("UP", "DOWN", "LEFT", "RIGHT"):
            self._pad.move(key)
        elif key in ("OK", KEY1) and self._cat is not None and self._pad.focus:
            self._start_blast(self._cat, self._pad.focus)
        return None

    def _start_blast(self, cat: universal.Category, record: str) -> None:
        codes = universal.codes_for(cat, record)
        if not codes:
            self._blast = {"state": "empty", "i": 0, "n": 0, "ok": 0, "data": b"", "name": record}
            return
        gen = self._orphan()
        self._blast = {"state": "running", "i": 0, "n": len(codes), "ok": 0,
                       "data": codes[0]["data"], "name": record, "error": None,
                       "codes": codes, "focus": 0, "manual_sending": False}
        self._pad.active = record
        threading.Thread(target=self._blast_worker, args=(gen, codes), daemon=True).start()

    def _blast_worker(self, gen: int, codes: list[dict]) -> None:
        fails = 0
        while True:
            # Read the resume cursor fresh each pass (not a `for` loop's own
            # counter): KEY1 "Resume" while paused can move the cursor
            # forward or back, and the worker must pick up from there.
            with self._lock:
                if gen != self._gen:
                    return
                i = None if self._blast["state"] == "paused" else self._blast["i"]
            if i is None:
                time.sleep(0.05)
                continue
            if i >= len(codes):
                break
            code = codes[i]
            with self._lock:
                if gen != self._gen:
                    return
                self._blast["data"] = code["data"]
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
            with self._lock:
                if gen != self._gen:
                    return
                self._blast["i"] = i + 1
            if not self._sleep(gen, _GAP_S):
                return
        with self._lock:
            if gen == self._gen:
                self._blast["state"] = "done" if self._blast["ok"] else "error"

    # --- universal pad: pause → fine-tune ---

    def _move_blast_focus(self, key: str) -> None:
        with self._lock:
            n = self._blast["n"]
            if key == "LEFT":
                self._blast["focus"] = max(0, self._blast["focus"] - 1)
            else:
                self._blast["focus"] = min(max(0, n - 1), self._blast["focus"] + 1)

    def _send_blast_focus(self) -> None:
        with self._lock:
            codes = self._blast.get("codes") or []
            focus = self._blast.get("focus", 0)
            if self._blast.get("manual_sending") or focus >= len(codes):
                return
            code = codes[focus]
            gen = self._gen
            self._blast["manual_sending"] = True
        threading.Thread(target=self._blast_manual_worker, args=(gen, code), daemon=True).start()

    def _blast_manual_worker(self, gen: int, code: dict) -> None:
        error = None
        ok = True
        try:
            ok = self._transmit(code, gen)
        except Exception as exc:  # noqa: BLE001 — shown on screen
            error = str(exc) or type(exc).__name__
        with self._lock:
            self._blast["manual_sending"] = False
            if gen != self._gen or not ok:
                return
            if error is None:
                self._blast["ok"] += 1
                self._blast["sent_at"] = time.monotonic()
            else:
                self._blast["error"] = error
                self._blast["send_error_at"] = time.monotonic()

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

    def _key_browse(self, key: str) -> str | None:
        # Action slots (number keys 4–8) are handled here; everything else —
        # navigation, OK, BACK — goes to FileBrowserScreen (ADR-0022).
        if key in _SLOT_KEYS:
            actions = self._browse_actions()
            slot = _SLOT_KEYS.index(key)
            if slot < len(actions):
                actions[slot][1]()
            return None
        result = self._browse_screen.on_key(key)
        if result == "BACK":
            self._goto(_HOME, 1)
        return None

    def _browse_actions(self) -> list[tuple[str, Callable[[], None]]]:
        """Slot actions for the focused Saved entry, left to right.

        Download/Update lives at the Saved root; Delete only appears for the
        user's own remotes (downloaded database files are read-only).
        """
        actions: list[tuple[str, Callable[[], None]]] = []
        if self._browse_screen.cwd == self._lib.user_root:
            label = tr("Update") if self._lib.has_database() else tr("Get DB")
            actions.append((label, self._open_download))
        entry = self._browse_screen.focused_entry
        if entry is not None and not entry.is_dir and self._lib.is_user_file(entry.path):
            actions.append((tr("Delete"), self._browse_delete))
        return actions

    def _open_download(self) -> None:
        self._dl = {"state": "confirm", "stage": "", "done": 0, "total": None,
                    "files": 0, "error": None}
        self._goto(_DOWNLOAD)

    def _browse_delete(self) -> None:
        entry = self._browse_screen.focused_entry
        if entry is None or entry.is_dir:
            return
        if self._lib.is_user_file(entry.path):
            self._modal = Modal(tr("Delete remote?"), clip(entry.path.stem, 24),
                                on_result=partial(self._do_delete_remote, path=entry.path))
        else:
            self._notice = tr("Downloaded remotes can't be deleted.")

    def _do_delete_remote(self, yes: bool, *, path: Path) -> None:
        if yes:
            self._lib.delete_remote(path)
            self._browse_screen.refresh()

    # --- saved remotes: database download ---------------------------------

    def _key_download(self, key: str) -> str | None:
        state = self._dl["state"]
        if key == "BACK":
            self._orphan()
            if state in ("running",):
                self._dl["state"] = "confirm"
                return None
            self._browse_screen.open_path(self._lib.user_root)
            self._goto(_BROWSE)
        elif key == "OK" and state in ("confirm", "error"):
            gen = self._orphan()
            self._dl = {"state": "running", "stage": "download", "done": 0, "total": None,
                        "files": 0, "error": None}
            threading.Thread(target=self._download_worker, args=(gen,), daemon=True).start()
        elif key == "OK" and state == "done":
            self._browse_screen.open_path(self._lib.user_root)
            self._goto(_BROWSE)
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
        elif key in (KEY1, KEY2) and self._path is not None and self._lib.is_user_file(self._path):
            if key == KEY1:                                   # Learn
                self._remote_name = self._path.stem
                self._begin_listen()
            elif self._entries:                               # Delete
                name = self._entries[self._sel]["name"]
                self._modal = Modal(tr("Delete button?"), clip(name, 24),
                                    on_result=partial(self._do_delete_button, name=name))
        elif key == "BACK":
            self._orphan()
            self._sending = False
            if self._path is not None:
                self._browse_screen.open_path(self._path.parent)
            self._goto(_BROWSE)
        return None

    def _do_delete_button(self, yes: bool, *, name: str) -> None:
        if yes and self._path is not None:
            self._lib.delete_button(self._path, name)
            if self._path.exists():
                self._entries = self._lib.entries(self._path)
                self._sel = min(self._sel, len(self._entries) - 1)
            else:
                self._browse_screen.open_path(self._path.parent)
                self._goto(_BROWSE)

    def _send_entry(self, entry: dict[str, str]) -> None:
        code = entry_to_code(entry)
        if code is None:
            self._notice = tr("Unsupported signal type in this file.")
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
            self._notice = tr("Send failed: {error}").format(error=error) if error else None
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
                self._open_remote(path)
            else:
                self._goto(_HOME, 2)
        elif key in ("OK", KEY1) and not self._listening:
            if self._captured is not None and key == "OK":
                count = len(self._lib.entries(self._lib.remote_path(self._remote_name))) \
                    if self._lib.remote_path(self._remote_name).exists() else 0
                self._editor = StringEditor(tr("Button {count}").format(count=count + 1))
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
                    self._notice = tr("Could not save: {error}").format(error=tr(str(exc)))
                    return None
                self._captured = None
                self._open_remote(path)
                self._sel = next((i for i, e in enumerate(self._entries) if e["name"] == name), 0)
                self._notice = tr("Saved: {name}. 4 learns another.").format(name=name)
                self._notice_variant = "success"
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
        draw_tool_header(c, img, tr("IR REMOTE"), title_color=t.accent, bg_color=t.status_bg)
        top = HEADER_H + _PAD_Y
        # ADR-0023: _REMOTE/_LEARN sometimes draw the (taller) action bar
        # depending on runtime state (a loaded user file, a captured signal);
        # reserve for that worst case rather than plumbing the exact
        # condition through to here.
        footer_reserve = ACTION_BAR_H + 1 if self._screen in (_REMOTE, _LEARN) else HINT_H + _PAD_Y
        body = (_PAD_X, top, w - 2 * _PAD_X, h - footer_reserve - top)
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
        count = len(universal.CATEGORIES)
        self._home_items[0].right_text = ntr("1 type", "{n} types", count).format(n=count)
        self._home_items[1].right_text = tr("browse") if self._lib.has_database() else tr("get DB")
        self._home_menu.select(self._sel)
        # same vertical rhythm as every other screen in this tool: reserve
        # HEADER_H (not ListMenuScreen's own default status_bar_h) below the
        # (dead, painted-over-by-the-shell) header this tool draws in render().
        self._home_menu.render(c, img, replace(t, status_bar_h=HEADER_H))

    def _render_uni_list(self, c, img, t, body) -> None:
        self._uni_menu.select(self._sel)
        self._uni_menu.render(c, img, replace(t, status_bar_h=HEADER_H))   # see _render_home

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
        paused = b["state"] == "paused"
        RadarPulse(anim_phase(0.9) if running else 0.0,
                   color=t.accent if running else (WARNING if paused else t.muted),
                   bg=t.bg).render(c, img, (px, y, 48, 48))
        tx = px + 54
        if paused:
            codes = b.get("codes") or []
            focus = b.get("focus", 0)
            data = codes[focus]["data"] if focus < len(codes) else b["data"]
            c.text((tx, y + 2), tr("Paused"), font=sm, fill=WARNING)
            c.text((tx, y + 18), _fit(small, f"{b['name']}  ({focus + 1}/{b['n']})", pw - 54),
                   font=small, fill=t.fg)
            PulseTrain(durations_of(data), color=WARNING).render(c, img, (px, y + 54, pw, 18))
            manual_sending = b.get("manual_sending")
            sent_at = b.get("sent_at")
            just_sent = sent_at is not None and time.monotonic() - sent_at < _SENT_FLASH_S
            # The right panel is only ~150px wide (the pad takes the rest) —
            # one line long enough to mention both OK and the arrows gets
            # clipped before the arrow instruction, so it is split in two.
            if manual_sending:
                line1, color1 = tr("Sending..."), t.fg
            elif just_sent:
                line1, color1 = tr("Sent!"), SUCCESS
            else:
                line1, color1 = tr("OK sends this code."), t.muted
            c.text((px, y + 76), _fit(small, line1, pw), font=small, fill=color1)
            c.text((px, y + 88), _fit(small, tr("◄► fine-tunes"), pw),
                   font=small, fill=t.muted)
            self._uni_action_bar(c, img, [tr("Resume"), tr("Send")])
            return
        if running:
            # The two info lines are anchored to the bottom of `body` (not a
            # fixed y+96/+108): HINT_H has grown since this was tuned, and
            # the fixed offsets ended up under the footer (found by
            # rendering this screen, not a test).
            c.text((tx, y + 2), tr("Trying codes"), font=sm, fill=WARNING)
            c.text((tx, y + 18), tr("{current} of {total}").format(
                current=b["i"] + 1, total=b["n"]), font=small, fill=t.fg)
            ProgressBar(b["i"] / max(b["n"], 1), color=t.accent).render(
                c, img, (px, y + 54, pw, 8))
            PulseTrain(durations_of(b["data"]), color=t.accent).render(
                c, img, (px, y + 68, pw, 18))
            c.text((px, y + h - 24), tr("Watch the device."), font=small, fill=t.muted)
            self._uni_action_bar(c, img, [tr("Pause")])
            return
        if b["state"] == "idle":
            foc = self._pad.focused
            if foc is not None and self._cat is not None:
                n = universal.code_count(self._cat, foc.key)
                c.text((tx, y + 2), foc.label, font=sm, fill=t.fg)
                c.text((tx, y + 18), ntr("1 code", "{n} codes", n).format(n=n),
                       font=small, fill=t.muted)
            c.text((px, y + 56), tr("Point at the device,"), font=small, fill=t.fg)
            c.text((px, y + 68), tr("then press OK. Every"), font=small, fill=t.muted)
            c.text((px, y + 80), tr("known code is tried."), font=small, fill=t.muted)
            self._uni_action_bar(c, img, [tr("Send")])
            return
        if b["state"] in ("done", "stopped"):
            # Alert holds the short headline; the next step goes on its own line below
            # so it is never cut at the screen edge (the panel is only ~150 px wide).
            if b["state"] == "done":
                sent = b["ok"]
                c.text((tx, y + 2), tr("Finished"), font=sm, fill=SUCCESS)
                c.text((tx, y + 18), _fit(small, ntr(
                    "1 code sent", "{n} codes sent", sent).format(n=sent), pw - 54),
                       font=small, fill=t.fg)
                msg, variant, nxt = tr("Did it react?"), "success", tr("No? OK tries again.")
            else:
                c.text((tx, y + 2), tr("Stopped"), font=sm, fill=WARNING)
                c.text((tx, y + 18), _fit(small, tr("Code {current}/{total}").format(
                    current=b["i"] + 1, total=b["n"]), pw - 54),
                       font=small, fill=t.fg)
                msg, variant, nxt = tr("Maybe that one!"), "warning", tr("OK tries all again.")
            draw_alert(img, (px, y + 56, px + pw, y + 74), msg, draw=c, variant=variant)
            c.text((px, y + 80), _fit(small, nxt, pw), font=small, fill=t.muted)
        elif b["state"] == "error":
            draw_alert(img, (px, y + 56, px + pw, y + 74), tr("Send failed."),
                       draw=c, variant="error")
            c.text((px, y + 80), _fit(small, str(b.get("error")), pw), font=small, fill=t.fg)
            c.text((px, y + 92), tr("Check IR > Settings"), font=small, fill=t.muted)
        else:   # b["state"] == "empty"
            draw_alert(img, (px, y + 56, px + pw, y + 74), tr("No codes here."),
                       draw=c, variant="warning")
            c.text((px, y + 80), tr("Try another button."), font=small, fill=t.muted)
        self._hints(c, img, t, [("OK", tr("Send")), ("ESC", tr("Back"))])

    def _uni_action_bar(self, c, img, labels: list[str]) -> None:
        caps = getattr(self._ctx, "capabilities", None)
        render_action_bar(c, img, labels,
                          base_centers=caps.action_slot_centers if caps else None,
                          key_labels=caps.action_slot_key_labels if caps else None)

    # --- saved remotes -----------------------------------------------------

    def _render_browse(self, c, img, t, body) -> None:
        # same vertical rhythm as every other screen in this tool: reserve HEADER_H
        # (not FileBrowserScreen's own default status_bar_h) below the (dead,
        # painted-over-by-the-shell) header this tool draws in render().
        labels = [label for label, _ in self._browse_actions()]
        self._browse_screen.render(c, img, replace(t, status_bar_h=HEADER_H),
                                   hints=[("OK", tr("Open")), ("ESC", tr("Back"))],
                                   actions=labels or None)
        self._notice_bar(c, img, t, body, "warning")

    def _render_download(self, c, img, t, body) -> None:
        x, y, w, h = body
        d = self._dl
        small = _default_font(t.font_size_xs)
        step = {"confirm": 0, "error": 0, "done": 3}.get(
            d["state"], 1 if d["stage"] == "unpack" else 0)
        StepTracker([tr(label) for label in _DL_STEPS], step).render(
            c, img, (x, y, w, _STEPS_H))
        y += _STEPS_H
        if d["state"] == "confirm":
            draw_alert(img, (x, y, x + w, y + 18), tr("Needs Wi-Fi. ~18 MB download."),
                       draw=c, variant="info")
            c.text((x, y + 26), tr("Gets thousands of ready-made remotes"),
                   font=small, fill=t.fg)
            c.text((x, y + 38), tr("(Flipper-IRDB, CC0) from GitHub and"),
                   font=small, fill=t.muted)
            c.text((x, y + 50), tr("saves them in ~/.flint/ir/Community Database"),
                   font=small, fill=t.muted)
            c.text((x, y + 62), tr("(about 100 MB of storage)."), font=small, fill=t.muted)
            self._hints(c, img, t, [("OK", tr("Download")), ("ESC", tr("Cancel"))])
        elif d["state"] == "running":
            RadarPulse(anim_phase(), color=t.accent, bg=t.bg, outward=False).render(
                c, img, (x, y, 56, 56))
            tx = x + 68
            unpack = d["stage"] == "unpack"
            c.text((tx, y + 2), tr("Unpacking...") if unpack else tr("Downloading..."),
                   font=_default_font(t.font_size_md), fill=WARNING)
            if unpack:
                done = d["done"]
                c.text((tx, y + 22), ntr("1 remote", "{n} remotes", done).format(n=done),
                       font=small, fill=t.fg)
                frac = (anim_phase(1.6) if d["done"] == 0 else min(1.0, d["done"] / 9000))
            else:
                mb = d["done"] / 1_000_000
                tot = d["total"]
                text = (tr("{downloaded:.1f} MB of {total:.1f} MB").format(
                    downloaded=mb, total=tot / 1_000_000) if tot
                    else tr("{downloaded:.1f} MB").format(downloaded=mb))
                c.text((tx, y + 22), text,
                       font=small, fill=t.fg)
                frac = d["done"] / tot if tot else anim_phase(1.6)
            ProgressBar(frac, color=t.accent).render(c, img, (tx, y + 40, w - 68, 8))
            self._hints(c, img, t, [("ESC", tr("Cancel"))])
        elif d["state"] == "done":
            files = d["files"]
            msg = ntr("Done! {n} remote saved.", "Done! {n} remotes saved.", files).format(n=files)
            draw_alert(img, (x, y, x + w, y + 18), msg,
                       draw=c, variant="success")
            c.text((x, y + 26), tr("Open Saved remotes > Community Database and"),
                   font=small, fill=t.fg)
            c.text((x, y + 38), tr("pick your device's brand, then the model."),
                   font=small, fill=t.muted)
            self._hints(c, img, t, [("OK", tr("Browse")), ("ESC", tr("Back"))])
        else:
            draw_alert(img, (x, y, x + w, y + 18), clip(str(d["error"]), 40),
                       draw=c, variant="error")
            tips = (tr("Check the Wi-Fi connection (the device"),
                    tr("must reach github.com), then press OK."),
                    tr("Or copy .ir files to ~/.flint/ir."))
            for i, line in enumerate(tips):
                c.text((x, y + 26 + i * 12), line, font=small, fill=t.muted)
            self._hints(c, img, t, [("OK", tr("Retry")), ("ESC", tr("Back"))])

    def _sent_recently(self) -> bool:
        return self._sent_at is not None and time.monotonic() - self._sent_at < _SENT_FLASH_S

    def _render_remote(self, c, img, t, body) -> None:
        x, y, w, h = body
        entries = self._entries
        left_w = w * 11 // 20
        self._render_list(c, t, (x, y, left_w, h - (18 if self._notice else 0)),
                          [(e["name"], "") for e in entries], self._sel)
        px, pw = x + left_w + 6, w - left_w - 6
        small = _default_font(t.font_size_xs)

        # The loaded remote's filename gets its own strip above the radar
        # pulse, inside the content area (y >= top), not the header:
        # AppShell paints the global status bar over y < theme.status_bar_h
        # *after* the tool renders (pixie/app_shell.py), so a badge drawn in
        # draw_tool_header's own HEADER_H strip used to be clipped to a
        # sliver. This view has no vertical slack to spare (the right pane
        # already reaches y+110 of a ~121px-tall body), so instead of adding
        # a row, the radar shrinks by the same amount and keeps the same
        # bottom edge (y+52) — every offset below it (PulseTrain, labels)
        # is unchanged.
        label = clip(self._path.stem if self._path else "", 16)
        bw = int(_default_font(t.font_size_xs).getlength(label)) + 8
        badge_h = 14
        draw_badge(img, (img.width - bw - 4, y + 1, img.width - 4, y + 1 + badge_h), label,
                   draw=c, variant="cyan")
        radar_size = 52 - badge_h - 2
        RadarPulse(
            anim_phase(0.9) if self._sending else 0.0,
            color=t.accent if (self._sending or self._sent_recently()) else t.muted, bg=t.bg,
        ).render(c, img, (px + (pw - radar_size) // 2, y + badge_h + 2, radar_size, radar_size))
        sm = _default_font(t.font_size_sm)
        if entries:
            e = entries[min(self._sel, len(entries) - 1)]
            code = entry_to_code(e)
            if code is not None:
                PulseTrain(durations_of(code["data"]), color=t.accent).render(
                    c, img, (px, y + 56, pw, 24))
            c.text((px, y + 84), _fit(sm, e["name"], pw), font=sm, fill=t.fg)
            # The description shares its row with the Sending/Sent status
            # below (there's no room for both in a ~115px-tall body) — the
            # notice bar covers the bottom of the panel, and an active/recent
            # send is more useful to show than the static description.
            if not self._notice and not (self._sending or self._sent_recently()):
                c.text((px, y + 98), _fit(small, _describe(e), pw), font=small, fill=t.muted)
        else:
            # Stop short of the badge drawn above instead of running under
            # it full-width (that would paint over and hide it again).
            draw_alert(img, (x, y, img.width - bw - 8, y + 18), tr("Empty remote. 4 to learn."),
                       draw=c, variant="info")
        if not self._notice:
            # Same row the description uses when idle (y+98) — the two are
            # mutually exclusive above — rather than a fixed y+110, which
            # drifted under the footer once HINT_H grew (found by rendering
            # this screen, not a test).
            status_y = y + 98
            if self._sending:
                c.text((px, status_y), tr("Sending..."), font=small, fill=WARNING)
            elif self._sent_recently():
                c.text((px, status_y), tr("Sent!"), font=small, fill=SUCCESS)
        self._notice_bar(c, img, t, body)

        user = self._path is not None and self._lib.is_user_file(self._path)
        if user:
            render_action_bar(c, img, [tr("Learn"), tr("Delete")], base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)
        else:
            self._hints(c, img, t, [("OK", tr("Send")), ("ESC", tr("Back"))])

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
        StepTracker([tr(label) for label in _LEARN_STEPS], 0).render(
            c, img, (x, y, w, _STEPS_H))
        self._render_editor(
            c, img, t, (x, y + _STEPS_H, w, h - _STEPS_H), tr("Name this remote"),
            (tr("e.g. Living room TV."), tr("Type, or UP/DOWN to pick letters.")))
        self._hints(c, img, t, [("OK", tr("Next")), ("ESC", tr("Cancel"))])

    def _render_name_button(self, c, img, t, body) -> None:
        x, y, w, h = body
        StepTracker([tr(label) for label in _LEARN_STEPS], 2).render(
            c, img, (x, y, w, _STEPS_H))
        self._render_editor(
            c, img, t, (x, y + _STEPS_H, w, h - _STEPS_H),
            tr("What does this button do?"), (tr("e.g. Power, Vol +, Mute"),))
        self._hints(c, img, t, [("OK", tr("Save")), ("ESC", tr("Re-listen"))])

    def _render_learn(self, c, img, t, body) -> None:
        x, y, w, h = body
        StepTracker([tr(label) for label in _LEARN_STEPS],
                    2 if self._captured is not None else 1).render(
            c, img, (x, y, w, _STEPS_H))
        y += _STEPS_H
        small = _default_font(t.font_size_xs)
        if self._listening:
            RadarPulse(anim_phase(), color=t.accent, bg=t.bg, outward=False).render(
                c, img, (x, y, 64, 64))
            tx = x + 76
            c.text((tx, y + 2), tr("Listening..."),
                   font=_default_font(t.font_size_md), fill=WARNING)
            c.text((tx, y + 20), tr("Point your real remote at"), font=small, fill=t.fg)
            c.text((tx, y + 32), tr("the device; press ONE button."), font=small, fill=t.fg)
            elapsed = time.monotonic() - self._listen_started
            left = max(0, int(_RECEIVE_TIMEOUT_S - elapsed + 0.999))
            ProgressBar(elapsed / _RECEIVE_TIMEOUT_S, color=WARNING).render(
                c, img, (tx, y + 50, w - 76, 8))
            c.text((tx, y + 60), tr("{seconds}s left").format(seconds=left),
                   font=small, fill=t.muted)
            self._hints(c, img, t, [("ESC", tr("Cancel"))])
        elif self._captured is not None:
            data = self._captured["data"]
            PulseTrain(durations_of(data), color=t.accent).render(c, img, (x, y, w, 32))
            c.text((x, y + 36), clip(tr("Remote: {name}").format(name=self._remote_name), 30),
                   font=_default_font(t.font_size_md), fill=t.fg)
            c.text((x, y + 52), signal_detail(data, self._captured["freq"]), font=small, fill=t.muted)
            # Anchored to the bottom of the remaining space (h - _STEPS_H,
            # already consumed by the step tracker above) instead of a fixed
            # offset from the top, so it never overlaps the action bar below
            # it — same overflow bug as rf_scan's _render_captured.
            draw_alert(img, (x, y + (h - _STEPS_H) - 18, x + w, y + (h - _STEPS_H)),
                        tr("Got it! OK names it, 4 retries."), draw=c, variant="success")
            render_action_bar(c, img, [tr("Retry")], base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)
        else:
            msg = (tr("Nothing heard.") if self._error == "nothing"
                   else clip(tr("Error: {error}").format(error=self._error), 34))
            draw_alert(img, (x, y, x + w, y + 18), msg, draw=c, variant="error")
            tips = ((tr("Hold the real remote 5-10 cm from the"),
                     tr("device's IR window, press a button once,"),
                     tr("then press OK to try again.")) if self._error == "nothing" else (
                     tr("The IR receiver may be off or not wired."),
                     tr("Check IR > Settings (receiver pin),"),
                     tr("then press OK to try again.")))
            for i, line in enumerate(tips):
                c.text((x, y + 26 + i * 14), line, font=small, fill=t.muted)
            self._hints(c, img, t, [("OK", tr("Retry")), ("ESC", tr("Cancel"))])
