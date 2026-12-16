from __future__ import annotations

import errno
import hashlib
import json
import struct
import threading
import time
from enum import Enum, auto
from pathlib import Path
from typing import TYPE_CHECKING


from flint.core.i18n import N_, ntr, tr
from flint.core.paths import flint_home
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.ui.focus import FocusRing
from flint.ui.key_hints import render_key_hints, render_action_bar, ACTION_BAR_H, HINT_H as _HINT_H
from flint.ui.primitives import draw_tool_header, HEADER_H, draw_alert
from pixie.screens.file_browser_screen import FileBrowserScreen
from flint.ui.theme import Theme
from pixie.keys import KEY1, KEY2
from pixie.widgets.modal import Modal
from pixie.widgets.context_menu import ContextMenu
from pixie.widgets.stat_card import StatCard
from pixie.text_entry import open_text_entry
from pixie.widgets.stats_grid import StatsGrid
from pixie.widgets.string_editor import StringEditor
from tools.nfc._ndef import parse_message as _parse_ndef, NdefError
from tools.nfc._nfcfile import parse_path as _parse_nfc_path, NfcFileError
from tools.rf._subfile import load as _load_sub, SubFileError

if TYPE_CHECKING:
    from flint.core.context import FlintContext

# --- Loot-aware Details (ADR-0034 canonical ~/.flint/loot; formerly a
# separate "Loot Browser" tool, folded in here so there is exactly one file
# browser — see adr/INDEX.md and the PR that merged the two). Parsing reuses
# existing format modules where they exist (tools/nfc/_nfcfile.py,
# tools/nfc/_ndef.py, tools/rf/_subfile.py); .hccapx/.pcap/.cap have no
# parser elsewhere in the repo, so a minimal best-effort reader lives below.

_PCAP_MAGIC_LE = b"\xd4\xc3\xb2\xa1"
_PCAP_MAGIC_BE = b"\xa1\xb2\xc3\xd4"
_LINKTYPE_NAMES = {1: "Ethernet", 105: "IEEE 802.11", 119: "Prism", 127: "Radiotap"}


def _loot_format_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n // 1024} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def _iter_pcap_packets(data: bytes):
    """Minimal libpcap reader (no pcapng support). Yields (packet_bytes, linktype) pairs."""
    if len(data) < 24:
        return
    if data[:4] == _PCAP_MAGIC_LE:
        endian = "<"
    elif data[:4] == _PCAP_MAGIC_BE:
        endian = ">"
    else:
        return
    linktype = struct.unpack(endian + "I", data[20:24])[0]
    off = 24
    while off + 16 <= len(data):
        _, _, caplen, _ = struct.unpack(endian + "IIII", data[off:off + 16])
        off += 16
        if caplen < 0 or off + caplen > len(data):
            break
        yield data[off:off + caplen], linktype
        off += caplen


def _pcap_summary(data: bytes) -> tuple[int, list[tuple[str, int]]]:
    count = 0
    proto_counts: dict[str, int] = {}
    for pkt, linktype in _iter_pcap_packets(data):
        count += 1
        if linktype == 1 and len(pkt) >= 14:
            ethertype = struct.unpack(">H", pkt[12:14])[0]
            name = {0x0800: "IPv4", 0x0806: "ARP", 0x86DD: "IPv6"}.get(ethertype, f"0x{ethertype:04X}")
        else:
            name = _LINKTYPE_NAMES.get(linktype, f"link {linktype}")
        proto_counts[name] = proto_counts.get(name, 0) + 1
    top = sorted(proto_counts.items(), key=lambda kv: -kv[1])[:3]
    return count, top


def _extract_beacon(data: bytes) -> tuple[str | None, str | None]:
    """First beacon/probe-response frame's SSID + BSSID from a pcap capture
    (radiotap or bare 802.11 link type). Best-effort — no 802.11 frame parser
    exists elsewhere in the repo for loot files."""
    for pkt, linktype in _iter_pcap_packets(data):
        frame = pkt
        if linktype == 127:  # radiotap
            if len(frame) < 4:
                continue
            rt_len = struct.unpack("<H", frame[2:4])[0]
            if rt_len > len(frame):
                continue
            frame = frame[rt_len:]
        elif linktype != 105:
            continue
        if len(frame) < 24:
            continue
        fc0 = frame[0]
        ftype = (fc0 >> 2) & 0x3
        subtype = (fc0 >> 4) & 0xF
        if ftype != 0 or subtype not in (5, 8):  # probe response / beacon
            continue
        bssid = frame[10:16]
        body = frame[24:]
        if subtype == 8 and len(body) >= 12:
            body = body[12:]  # fixed fields: timestamp(8) + interval(2) + capability(2)
        ssid = None
        i = 0
        while i + 2 <= len(body):
            tag_id, tag_len = body[i], body[i + 1]
            if i + 2 + tag_len > len(body):
                break
            if tag_id == 0:
                ssid = body[i + 2:i + 2 + tag_len].decode("utf-8", "replace")
                break
            i += 2 + tag_len
        return ssid, ":".join(f"{b:02x}" for b in bssid)
    return None, None


def _parse_hccapx(data: bytes) -> tuple[str, str]:
    """hashcat hccapx v4 fixed record: signature(4) version(4)
    message_pair(1) essid_len(1) essid(32) keyver(1) keymic(16) mac_ap(6)...
    No parser for this format exists elsewhere in the repo."""
    if len(data) < 65 or data[:4] != b"HCPX":
        raise ValueError("not a valid .hccapx file")
    essid_len = data[9]
    essid = data[10:10 + min(essid_len, 32)].decode("utf-8", "replace")
    bssid = ":".join(f"{b:02x}" for b in data[59:65])
    return essid, bssid


def _loot_handshake_cards(path: Path, ext: str) -> list[StatCard]:
    data = path.read_bytes()
    ssid: str | None
    bssid: str | None
    if ext == ".hccapx":
        ssid, bssid = _parse_hccapx(data)
    else:
        ssid, bssid = _extract_beacon(data)
    ts = time.strftime("%Y-%m-%d %H:%M", time.localtime(path.stat().st_mtime))
    return [
        StatCard(tr("SSID"), ssid or tr("Unknown")),
        StatCard(tr("BSSID"), bssid or tr("Unknown")),
        StatCard(tr("TIMESTAMP"), ts),
    ]


def _loot_pcap_cards(path: Path) -> list[StatCard]:
    data = path.read_bytes()
    count, top = _pcap_summary(data)
    top_str = ", ".join(f"{name}:{n}" for name, n in top) or "—"
    return [
        StatCard(tr("PACKETS"), str(count)),
        StatCard(tr("SIZE"), _loot_format_size(path.stat().st_size)),
        StatCard(tr("TOP PROTO"), top_str[:20]),
    ]


def _loot_sub_cards(path: Path) -> list[StatCard]:
    sub = _load_sub(path)
    info = (
        ntr("1 sample", "{n} samples", len(sub.raw)).format(n=len(sub.raw))
        if sub.is_raw
        else f"key={sub.key:X} bits={sub.bits}"
    )
    return [
        StatCard(tr("PROTOCOL"), sub.protocol),
        StatCard(tr("FREQUENCY"), f"{sub.freq_mhz:.3f} MHz"),
        StatCard(tr("INFO"), info),
    ]


def _loot_nfc_cards(path: Path) -> list[StatCard]:
    nfc_file = _parse_nfc_path(path)
    uid = " ".join(f"{b:02X}" for b in nfc_file.uid) or "—"
    ndef_summary = "—"
    pages = nfc_file.get_prefixed("Page ")
    if pages:
        try:
            raw = b"".join(bytes.fromhex(v.replace(" ", "")) for _, v in pages)
        except ValueError:
            raw = b""
        idx = raw.find(b"\x03")
        if idx != -1 and idx + 1 < len(raw):
            length = raw[idx + 1]
            payload = raw[idx + 2:idx + 2 + length]
            try:
                records = _parse_ndef(payload)
                if records:
                    ndef_summary = records[0].summary or records[0].type or "—"
            except NdefError:
                ndef_summary = tr("unreadable")
    return [
        StatCard(tr("UID"), uid),
        StatCard(tr("TAG TYPE"), nfc_file.device_type or nfc_file.filetype),
        StatCard(tr("NDEF"), ndef_summary[:20]),
    ]


def _loot_json_cards(path: Path) -> list[StatCard]:
    obj = json.loads(path.read_text())
    data = obj if isinstance(obj, dict) else {}
    uid = str(data.get("uid") or data.get("pan") or "—")
    tag_type = str(data.get("device_type") or data.get("type") or "—")
    ndef = str(data.get("ndef") or data.get("ssid") or "—")
    return [
        StatCard(tr("UID"), uid[:20]),
        StatCard(tr("TAG TYPE"), tag_type[:20]),
        StatCard(tr("NDEF"), ndef[:20]),
    ]


def _loot_detail_cards(path: Path) -> list[StatCard] | None:
    """Domain-specific detail cards for a recognized loot artifact type, or
    None if the extension isn't one of them — the caller then falls back to
    the generic size/modified/md5/created grid."""
    ext = path.suffix.lower()
    try:
        if ext in (".hccapx", ".cap"):
            return _loot_handshake_cards(path, ext)
        if ext == ".pcap":
            return _loot_pcap_cards(path)
        if ext == ".sub":
            return _loot_sub_cards(path)
        if ext == ".nfc":
            return _loot_nfc_cards(path)
        if ext == ".json":
            return _loot_json_cards(path)
    except (OSError, ValueError, NfcFileError, NdefError, SubFileError, json.JSONDecodeError):
        return None
    return None


class _State(Enum):
    BROWSE = auto()
    ACTION_MENU = auto()
    RENAME = auto()
    MOVE = auto()
    DETAILS = auto()
    EDITOR = auto()
    NEW_FOLDER = auto()


@flint_tool
class FileManagerTool:
    id = "file_manager"
    name = N_("File Manager")
    category = N_("System")
    icon = chr(0xF07C)  # fa-folder-open
    help_text = N_("""\
Browse, view, and manage files on the device storage.

# Controls
▲▼      Navigate
OK      Open / enter
4       Menu: rename, move, delete…
5       Jump to the loot folder
ESC     Go up / exit

# Editor / Move
4       Save the file / Move here
""")

    def __init__(self) -> None:
        self._root: Path = Path.home()
        self._loot_dir: Path = flint_home() / "loot"
        self._state: _State = _State.BROWSE
        self._browser: FileBrowserScreen | None = None
        self._ctx: FlintContext | None = None
        self._context_menu: ContextMenu | None = None
        self._context_action_ids: dict[str, str] = {}
        self._rename_editor: StringEditor | None = None
        self._rename_target: Path | None = None
        self._error: str | None = None
        self._modal: Modal | None = None
        self._pending_push: tuple | None = None
        self._delete_target: Path | None = None
        self._move_browser: FileBrowserScreen | None = None
        self._move_target: Path | None = None
        self._details_path: Path | None = None
        self._details_size: str = ""
        self._details_mtime: str = ""
        self._details_ctime: str = ""
        self._details_md5: str | None = None
        self._details_ready: bool = False
        self._editor_path: Path | None = None
        self._lines: list[str] = []
        self._lines_ready: bool = False
        self._editor_dirty: bool = False
        self._editor_error: str | None = None
        self._editor_truncated: bool = False
        self._editor_focus: FocusRing = FocusRing(1)
        self._line_editor: StringEditor | None = None
        self._mkdir_editor: StringEditor | None = None
        self._details_loot_cards: list[StatCard] | None = None

    def init(self, ctx: FlintContext) -> None:
        self._ctx = ctx
        self._state = _State.BROWSE
        self._browser = FileBrowserScreen(
            root=self._root,
            title=tr("FILE MANAGER"),
        )

    def deinit(self, ctx: FlintContext) -> None:
        self._browser = None
        self._state = _State.BROWSE

    def is_text_editing(self, ctx) -> bool:
        return (
            self._rename_editor is not None
            or self._mkdir_editor is not None
            or self._line_editor is not None
        )

    def on_key(self, ctx: FlintContext, key: str) -> str | tuple | None:
        if self._modal and self._modal.active:
            self._modal.on_key(key)
            return None
        if self._state == _State.BROWSE:
            return self._on_key_browse(ctx, key)
        if self._state == _State.ACTION_MENU:
            return self._on_key_action_menu(ctx, key)
        if self._state == _State.RENAME:
            return self._on_key_rename(ctx, key)
        if self._state == _State.MOVE:
            return self._on_key_move(ctx, key)
        if self._state == _State.NEW_FOLDER:
            return self._on_key_new_folder(ctx, key)
        if self._state == _State.DETAILS:
            return self._on_key_details(ctx, key)
        if self._state == _State.EDITOR:
            return self._on_key_editor(ctx, key)
        return None

    def _on_key_browse(self, ctx: FlintContext, key: str) -> str | None:
        if self._error:
            self._error = None
            return None
        assert self._browser is not None
        if key == "BACK":
            result = self._browser.on_key("BACK")
            if result == "BACK":
                return "BACK"
            return None
        if key == KEY2:
            # Slot 2 (physical key 5): jump straight to the canonical loot
            # folder (ADR-0034) instead of navigating there by hand.
            self._loot_dir.mkdir(parents=True, exist_ok=True)
            self._browser.open_path(self._loot_dir)
            return None
        # Slot 1 (KEY1, physical key 4) opens the action menu — handled by
        # FileBrowserScreen, which returns "ACTION" (ADR-0022).
        result = self._browser.on_key(key)
        if result == "ACTION":
            entry = self._browser.focused_entry
            # ".." is a navigation shortcut (FileBrowserScreen), not a real
            # folder — renaming/moving/deleting it would act on the parent
            # directory itself, so it gets no action menu.
            if entry is not None and entry.name != "..":
                self._enter_action_menu()
        elif key == "OK" and self._browser.focused_entry and not self._browser.focused_entry.is_dir:
            self._enter_action_menu()
        return None

    def _enter_action_menu(self) -> None:
        entry = self._browser.focused_entry if self._browser else None
        is_dir = entry.is_dir if entry else True
        if is_dir:
            actions = ["New Folder", "Rename", "Move", "Details", "Delete"]
        else:
            actions = ["New Folder", "Open/Edit", "Rename", "Move", "Details", "Delete"]
        name = entry.name if entry else ""
        title = name[:26] + "…" if len(name) > 26 else name
        self._context_action_ids = {tr(action): action for action in actions}
        self._context_menu = ContextMenu(
            title=title or tr("ACTIONS"),
            items=list(self._context_action_ids),
            on_select=lambda action: self._on_context_select(action),
        )
        self._state = _State.ACTION_MENU

    def _on_context_select(self, action: str) -> None:
        if self._ctx is not None:
            action_id = self._context_action_ids.get(action, action)
            self._pending_push = self._dispatch_action(self._ctx, action_id)

    def _on_key_action_menu(self, ctx: FlintContext, key: str) -> str | tuple | None:
        if self._pending_push is not None:
            result = self._pending_push
            self._pending_push = None
            return result
        if self._context_menu and self._context_menu.active:
            self._context_menu.on_key(key)
            if not self._context_menu.active and self._state == _State.ACTION_MENU:
                self._state = _State.BROWSE
        elif key == "BACK":
            self._state = _State.BROWSE
        if self._pending_push is not None:
            result = self._pending_push
            self._pending_push = None
            return result
        return None

    def _dispatch_action(self, ctx: FlintContext, action: str) -> tuple | None:
        entry = self._browser.focused_entry if self._browser else None
        if action == "New Folder":
            push = open_text_entry(
                tr("New Folder"), "",
                self._do_mkdir,
                ctx.capabilities.has_keyboard,
                context=tr("File Manager"),
            )
            if push is not None:
                return push
            self._mkdir_editor = StringEditor("")
            self._state = _State.NEW_FOLDER
        elif action == "Rename" and entry:
            self._rename_target = entry.path
            push = open_text_entry(
                tr("Rename"), entry.name,
                self._do_rename,
                ctx.capabilities.has_keyboard,
                context=tr("File Manager"),
            )
            if push is not None:
                return push
            self._rename_editor = StringEditor(entry.name)
            self._state = _State.RENAME
        elif action == "Move" and entry:
            self._move_target = entry.path
            self._move_browser = FileBrowserScreen(
                root=self._browser._cwd if self._browser else Path.home(),
                title=tr("MOVE: {name}").format(name=entry.name),
                mode="dir",
            )
            self._state = _State.MOVE
        elif action == "Details" and entry:
            self._enter_details(entry.path)
        elif action == "Delete" and entry:
            self._delete_target = entry.path
            label = entry.name + ("/" if entry.is_dir else "")
            self._modal = Modal(
                tr("DELETE"),
                tr("Delete {name}?\nThis cannot be undone.").format(name=label),
                confirm=tr("YES"),
                cancel=tr("NO"),
                on_result=self._on_delete_result,
            )
        elif action == "Open/Edit" and entry and not entry.is_dir:
            self._enter_editor_state(entry.path)
        return None

    def _on_delete_result(self, confirmed: bool) -> None:
        self._modal = None
        if not confirmed or self._delete_target is None:
            self._delete_target = None
            self._state = _State.BROWSE
            return
        target = self._delete_target
        self._delete_target = None
        try:
            if target.is_dir():
                target.rmdir()
            else:
                target.unlink()
        except OSError as exc:
            msg = str(exc)
            if "Directory not empty" in msg or exc.errno == 39:
                self._error = tr("Directory not empty")
            else:
                self._error = msg
        if self._browser:
            self._browser._load_entries()
        self._state = _State.BROWSE

    def _enter_editor_state(self, path: Path) -> None:
        self._editor_path = path
        self._lines = []
        self._lines_ready = False
        self._editor_dirty = False
        self._editor_error = None
        self._editor_truncated = False
        self._line_editor = None
        self._state = _State.EDITOR
        threading.Thread(target=self._load_file, args=(path,), daemon=True).start()

    def _load_file(self, path: Path) -> None:
        try:
            raw = path.read_bytes()
            if b"\x00" in raw[:512]:
                self._editor_error = tr("Binary file — cannot edit")
                self._lines_ready = True
                return
            text = raw.decode("utf-8", errors="replace")
            lines = text.splitlines()
            if len(lines) > 500:
                lines = lines[:500]
                self._editor_truncated = True
            self._lines = lines
        except OSError as exc:
            self._editor_error = str(exc)
        self._editor_focus = FocusRing(max(1, len(self._lines)))
        self._lines_ready = True

    def _on_key_editor(self, ctx: FlintContext, key: str) -> str | None:
        if self._line_editor is not None:
            result = self._line_editor.on_key(key)
            if result is True:   # OK — commit
                idx = self._editor_focus.index
                self._lines[idx] = self._line_editor.value
                self._editor_dirty = True
                self._line_editor = None
            elif result is False:  # BACK — cancel
                self._line_editor = None
            return None

        if key == "BACK":
            if self._editor_dirty:
                self._modal = Modal(
                    tr("UNSAVED"),
                    tr("Discard changes?"),
                    confirm=tr("YES"),
                    cancel=tr("NO"),
                    on_result=self._on_discard_result,
                )
            else:
                self._state = _State.BROWSE
            return None
        if key == KEY1:
            self._save_editor()
            return None
        if key == "UP":
            self._editor_focus.move_prev()
            return None
        if key == "DOWN":
            self._editor_focus.move_next()
            return None
        if key == "OK" and self._lines:
            idx = self._editor_focus.index
            self._line_editor = StringEditor(self._lines[idx])
            return None
        return None

    def _save_editor(self) -> None:
        if self._editor_path is None:
            return
        try:
            self._editor_path.write_text("\n".join(self._lines))
            self._editor_dirty = False
        except OSError as exc:
            self._error = str(exc)
        self._state = _State.BROWSE
        if self._browser:
            self._browser._load_entries()

    def _on_discard_result(self, confirmed: bool) -> None:
        self._modal = None
        if confirmed:
            self._editor_dirty = False
            self._state = _State.BROWSE

    def _render_editor(self, c: ScaledDraw, img, t: Theme) -> None:
        w, h = img.width, img.height
        title = self._editor_path.name if self._editor_path else tr("EDITOR")
        if self._editor_dirty:
            title += tr("  [modified]")
        if self._editor_truncated:
            title += tr("  [truncated]")
        draw_tool_header(c, img, title)

        font = _default_font(t.font_size_xs)
        top = HEADER_H + 2
        row_h = t.font_size_xs + 3
        visible = max(1, (h - top - ACTION_BAR_H - 1) // row_h)   # editor draws the action bar

        if self._editor_error:
            draw_alert(img, (0, top, w, top + 16), self._editor_error, draw=c, variant="error")
        elif not self._lines_ready:
            c.text((4, top + 4), tr("Loading…"), fill=t.muted, font=font)
        else:
            scroll = max(0, self._editor_focus.index - visible + 1)
            for i in range(visible):
                abs_i = scroll + i
                if abs_i >= len(self._lines):
                    break
                focused = self._editor_focus.is_focused(abs_i)
                y = top + i * row_h
                if focused:
                    c.rectangle([0, y - 1, w, y + row_h - 1], fill=t.status_bg)
                num = f"{abs_i + 1:3d} "
                line_text = (
                    self._line_editor.display
                    if (focused and self._line_editor)
                    else self._lines[abs_i]
                )
                c.text((2, y), num, fill=t.muted, font=font)
                c.text((26, y), line_text, fill=t.accent if focused else t.fg, font=font)

        if self._line_editor:
            render_key_hints(c, img, hints=[("◄ ►", tr("Cursor")), ("▲▼", tr("Char")), ("OK", tr("Confirm")), ("ESC", tr("Cancel"))], text_color=t.muted)
        else:
            assert self._ctx is not None
            render_action_bar(c, img, [tr("Save")], base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)

    def _enter_details(self, path: Path) -> None:
        self._details_path = path
        self._details_md5 = None
        self._details_ready = False
        self._details_loot_cards = None
        try:
            stat = path.stat()
            size = stat.st_size
            if size < 1024:
                self._details_size = f"{size} B"
            elif size < 1024 * 1024:
                self._details_size = f"{size / 1024:.1f} KB"
            else:
                self._details_size = f"{size / (1024*1024):.1f} MB"
            self._details_mtime = time.strftime("%b %d %H:%M", time.localtime(stat.st_mtime))
            self._details_ctime = time.strftime("%b %d %H:%M", time.localtime(stat.st_ctime))
        except OSError:
            self._details_size = "?"
            self._details_mtime = "?"
            self._details_ctime = "?"
        self._state = _State.DETAILS
        if path.is_file():
            self._details_loot_cards = _loot_detail_cards(path)
            if self._details_loot_cards is not None:
                self._details_md5 = tr("N/A")
                self._details_ready = True
            else:
                threading.Thread(target=self._compute_md5, args=(path,), daemon=True).start()
        else:
            self._details_md5 = tr("N/A")
            self._details_ready = True

    def _compute_md5(self, path: Path) -> None:
        try:
            h = hashlib.md5()
            with path.open("rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    h.update(chunk)
            self._details_md5 = h.hexdigest()
        except OSError:
            self._details_md5 = tr("error")
        self._details_ready = True

    def _on_key_details(self, ctx: FlintContext, key: str) -> str | None:
        if key == "BACK":
            self._state = _State.BROWSE
        return None

    def _render_details(self, c: ScaledDraw, img, t: Theme) -> None:
        draw_tool_header(c, img, tr("DETAILS"))
        w, h = img.width, img.height
        font = _default_font(t.font_size_sm)
        name = self._details_path.name if self._details_path else ""
        c.text((4, HEADER_H + 3), name, fill=t.accent, font=font)

        if self._details_loot_cards is not None:
            cards = self._details_loot_cards
        else:
            md5_display = (self._details_md5[:8] + "…") if self._details_md5 else tr("Computing…")
            cards = [
                StatCard(tr("SIZE"),     self._details_size),
                StatCard(tr("MODIFIED"), self._details_mtime),
                StatCard(tr("MD5"),      md5_display),
                StatCard(tr("CREATED"),  self._details_ctime),
            ]

        grid = StatsGrid(cards=cards)
        top = HEADER_H + t.font_size_sm + 8
        grid.render(c, img, rect=(4, top, w - 8, h - top - _HINT_H - 4))

        render_key_hints(c, img, hints=[("ESC", tr("Back"))], text_color=t.muted)

    def _on_key_move(self, ctx: FlintContext, key: str) -> str | None:
        assert self._move_browser is not None
        if key == "BACK":
            self._move_browser = None
            self._move_target = None
            self._state = _State.BROWSE
            return None
        if key in (KEY1, "ACTION"):
            dest_dir = self._move_browser._cwd
            assert self._move_target is not None
            new_path = dest_dir / self._move_target.name
            try:
                self._move_target.rename(new_path)
            except OSError as exc:
                if exc.errno == errno.EXDEV:
                    self._error = tr("Cannot move across devices")
                else:
                    self._error = str(exc)
            self._move_browser = None
            self._move_target = None
            self._state = _State.BROWSE
            if self._browser:
                self._browser._load_entries()
            return None
        self._move_browser.on_key(key)
        return None

    def _do_rename(self, new_name: str) -> None:
        new_name = new_name.strip()
        if not new_name or self._rename_target is None:
            self._error = tr("Name cannot be empty")
            return
        new_path = self._rename_target.parent / new_name
        try:
            self._rename_target.rename(new_path)
        except OSError as exc:
            self._error = str(exc)
        self._rename_target = None
        self._state = _State.BROWSE
        if self._browser:
            self._browser._load_entries()

    def _do_mkdir(self, name: str) -> None:
        name = name.strip()
        if not name:
            self._error = tr("Name cannot be empty")
            return
        cwd = self._browser._cwd if self._browser else Path.home()
        try:
            (cwd / name).mkdir()
        except OSError as exc:
            self._error = str(exc)
        self._state = _State.BROWSE
        if self._browser:
            self._browser._load_entries()

    def _on_key_rename(self, ctx: FlintContext, key: str) -> str | None:
        assert self._rename_editor is not None
        if key == "BACK":
            self._rename_editor = None
            self._rename_target = None
            self._state = _State.BROWSE
            return None
        if key == "OK":
            self._do_rename(self._rename_editor.value)
            self._rename_editor = None
            return None
        self._rename_editor.on_key(key)
        return None

    def _on_key_new_folder(self, ctx: FlintContext, key: str) -> str | None:
        assert self._mkdir_editor is not None
        if key == "BACK":
            self._mkdir_editor = None
            self._state = _State.BROWSE
            return None
        if key == "OK":
            self._do_mkdir(self._mkdir_editor.value)
            self._mkdir_editor = None
            return None
        self._mkdir_editor.on_key(key)
        return None

    def _render_new_folder(self, c: ScaledDraw, img, t: Theme) -> None:
        assert self._mkdir_editor is not None
        w, h = img.width, img.height
        pad_x, pad_y = 30, 45
        box_x0, box_y0 = pad_x, pad_y
        box_x1, box_y1 = w - pad_x, h - pad_y

        c.rectangle([0, 0, w, h], fill=t.bg)
        c.rectangle([box_x0, box_y0, box_x1, box_y1], fill=t.status_bg)
        c.rectangle([box_x0, box_y0, box_x1, box_y1], outline=t.muted, width=1)

        font = _default_font(t.font_size_sm)
        c.text((box_x0 + 8, box_y0 + 4), tr("NEW FOLDER"), fill=t.accent, font=font)
        c.line([(box_x0, box_y0 + 16), (box_x1, box_y0 + 16)], fill=t.muted, width=1)
        c.text((box_x0 + 8, box_y0 + 22), self._mkdir_editor.display, fill=t.fg, font=font)

        render_key_hints(c, img, hints=[("◄ ►", tr("Cursor")), ("▲▼", tr("Char")), ("OK", tr("Create")), ("ESC", tr("Cancel"))], text_color=t.muted)

    def _render_rename(self, c: ScaledDraw, img, t: Theme) -> None:
        assert self._rename_editor is not None
        w, h = img.width, img.height
        pad_x, pad_y = 30, 45
        box_x0, box_y0 = pad_x, pad_y
        box_x1, box_y1 = w - pad_x, h - pad_y

        c.rectangle([0, 0, w, h], fill=t.bg)
        c.rectangle([box_x0, box_y0, box_x1, box_y1], fill=t.status_bg)
        c.rectangle([box_x0, box_y0, box_x1, box_y1], outline=t.muted, width=1)

        font = _default_font(t.font_size_sm)
        c.text((box_x0 + 8, box_y0 + 4), tr("RENAME"), fill=t.accent, font=font)
        c.line([(box_x0, box_y0 + 16), (box_x1, box_y0 + 16)], fill=t.muted, width=1)
        c.text((box_x0 + 8, box_y0 + 22), self._rename_editor.display, fill=t.fg, font=font)

        render_key_hints(c, img, hints=[("◄ ►", tr("Cursor")), ("▲▼", tr("Char")), ("OK", tr("Save")), ("ESC", tr("Cancel"))], text_color=t.muted)

    def render(self, c: ScaledDraw, img, theme: Theme | None = None) -> None:
        t = theme or Theme()
        if self._state == _State.BROWSE:
            assert self._browser is not None
            assert self._ctx is not None
            self._browser.render(c, img, t, actions=[tr("Menu"), tr("Loot")], slot_centers=self._ctx.capabilities.action_slot_centers, slot_key_labels=self._ctx.capabilities.action_slot_key_labels)
        elif self._state == _State.ACTION_MENU:
            assert self._browser is not None
            self._browser.render(c, img, t)
            if self._context_menu and self._context_menu.active:
                self._context_menu.render(c, img, theme=t)
        elif self._state == _State.RENAME:
            assert self._browser is not None
            self._browser.render(c, img, t)
            self._render_rename(c, img, t)
        elif self._state == _State.NEW_FOLDER:
            assert self._browser is not None
            self._browser.render(c, img, t)
            self._render_new_folder(c, img, t)
        elif self._state == _State.MOVE:
            assert self._move_browser is not None
            assert self._ctx is not None
            self._move_browser.render(c, img, t, actions=[tr("Move")], slot_centers=self._ctx.capabilities.action_slot_centers, slot_key_labels=self._ctx.capabilities.action_slot_key_labels)
        elif self._state == _State.DETAILS:
            self._render_details(c, img, t)
        elif self._state == _State.EDITOR:
            self._render_editor(c, img, t)

        if self._modal and self._modal.active:
            self._modal.render(c, img)
        elif self._error:
            draw_alert(img, (0, 0, img.width, 16), self._error, draw=c, variant="error")
