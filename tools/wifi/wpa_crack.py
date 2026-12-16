from __future__ import annotations
from flint.core.i18n import N_, ntr, tr
import re
import threading
from pathlib import Path
from typing import Any, Callable


from flint.core.paths import flint_home
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import SUCCESS, WARNING, ERROR, INFO
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.theme import Theme
from pixie.screens.param_screen import ParamDef
from pixie.widgets.scrollable_table import ScrollableTable
from pixie.layout import text_row_height

# Custom flat header (title text at y=3, no gradient chrome); height derived
# from font metrics instead of a hand-picked literal (ADR-0020). Theme(), not
# pixie.tokens.TEXT_SIZE, is the source here — raw_color_guard bans tools/
# from importing raw tokens directly (Theme.font_size_xs == TEXT_SIZE["xs"]).
_HEADER_H = 3 + text_row_height(Theme().font_size_xs)
_PAD_X = 4
_PAD_Y = 2

# Canonical loot directory (ADR-0034). Pwnagotchi's own handshake directory
# is a different application's data, not flint's — left as its real absolute
# path (pwnagotchi runs as root) rather than folded into flint_home().
_LOOT_DIR = flint_home() / "loot" / "CrackedWPA"
_HANDSHAKE_DIRS: list[Path] = [
    flint_home() / "loot" / "Handshakes",
    Path("/root/loot/Pwnagotchi/handshakes"),
]

# aircrack-ng output patterns
_RE_PROGRESS = re.compile(
    r"\[\d+:\d+:\d+\]\s+([\d,]+)(?:/[\d,]+)?\s+keys?\s+tested\s+\(([^\)]+)\)"
)
_RE_KEY_FOUND = re.compile(r"KEY FOUND!\s*\[\s*(.+?)\s*\]")
_RE_ANSI = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")
_RE_NET = re.compile(
    r"^\s*\d+\s+([0-9A-Fa-f:]{17})\s+(.+?)\s+(WPA|WEP|OPN)\s+\((\d+)\s+handshake"
)


def _fmt_elapsed(secs: int) -> str:
    m, s = divmod(secs, 60)
    return f"{m:02d}:{s:02d}"


def _fmt_keys(count: int) -> str:
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f}M"
    if count >= 1_000:
        return f"{count / 1_000:.1f}K"
    return str(count)


@flint_tool
class WpaCrack:
    id = "wpa_crack"
    name = N_('WPA Crack')
    category = N_('WiFi')
    icon = chr(0xF084)  # fa-key
    help_text = N_('Offline WPA/WPA2 dictionary attack against a captured handshake.\n\n# Controls\n▲▼      Select handshake / wordlist\nOK      Start crack\nESC     Exit\n')

    cli_params: list[ParamDef] = [
        ParamDef(key="target", label=tr('Target'), type="string", default=""),
        ParamDef(key="wordlist", label=tr('Wordlist'), type="string", default=""),
        ParamDef(key="bssid", label=tr('BSSID'), type="string", default=""),
    ]

    def __init__(self) -> None:
        self._phase = "files"  # files | analyzing | network_select | wordlist | cracking | results
        self._ctx: Any = None

        # file list state
        self._targets: list[dict] = []  # [{path, name, size_kb}]
        self._wordlists: list[Path] = []
        self._selected_idx = 0
        self._scroll_offset = 0

        # selected target + crack config
        self._target_path: str | None = None
        self._bssid: str | None = None
        self._wordlist_path: str | None = None
        self._networks: list[dict] = []  # [{bssid, essid, hs_count}]

        # cracking live state (written by worker thread, read by render)
        self._lock = threading.Lock()
        self._running = False
        self._keys_tested = 0
        self._speed = ""
        self._elapsed = 0
        self._found_key = ""
        self._loot_saved = False
        self._status = ""
        self._error: str | None = None

        self._file_table: ScrollableTable | None = None
        self._wl_table: ScrollableTable | None = None
        self._net_table: ScrollableTable | None = None

    # ------------------------------------------------------------------
    # Tool contract
    # ------------------------------------------------------------------

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._phase = "files"
        self._selected_idx = 0
        self._scroll_offset = 0
        self._running = False
        self._error = None
        self._found_key = ""
        self._loot_saved = False
        self._status = N_("Scanning...")
        self._targets = self._scan_targets()
        self._wordlists = self._find_wordlists()
        self._file_table = self._build_file_table()
        self._status = (
            f"{len(self._targets)} target(s) found"
            if self._targets
            else N_("No .cap files found")
        )

    def deinit(self, ctx: Any) -> None:
        self._running = False

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        import time

        if self._running:
            emit({"type": "line", "text": "wpa crack is already running"})
            return

        self.init(ctx)
        target = str(args.get("target") or (self._targets[0]["path"] if self._targets else ""))
        wordlist = str(args.get("wordlist") or (str(self._wordlists[0]) if self._wordlists else ""))
        bssid = str(args.get("bssid") or "").strip() or None

        if not target or not wordlist:
            emit({"type": "line", "text": "no handshake target or wordlist available"})
            return

        self._target_path = target
        self._wordlist_path = wordlist
        self._bssid = bssid
        self._start_crack()
        emit({"type": "line", "text": f"cracking starting: target={target} wordlist={wordlist}"})

        reported_status = ""
        while self._running and not should_stop():
            with self._lock:
                status = self._status
            if status != reported_status:
                emit({"type": "line", "text": status})
                reported_status = status
            time.sleep(0.5)

        if self._running:
            self._running = False

        with self._lock:
            found = self._found_key
            error = self._error
            tested = self._keys_tested
            elapsed = self._elapsed

        if error:
            emit({"type": "line", "text": f"error: {error}"})
        emit({"type": "result", "data": {
            "found_key": found,
            "keys_tested": tested,
            "elapsed": elapsed,
        }})

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        _t = theme or Theme()
        c.rectangle([(0, 0), (img.width, img.height)], fill=_t.bg)
        if self._phase == "files":
            self._render_files(c, img, _t)
        elif self._phase == "analyzing":
            self._render_analyzing(c, img, _t)
        elif self._phase == "network_select":
            self._render_network_select(c, img, _t)
        elif self._phase == "wordlist":
            self._render_wordlist(c, img, _t)
        elif self._phase == "cracking":
            self._render_cracking(c, img, _t)
        else:  # results
            self._render_results(c, img, _t)

    def on_key(self, ctx: Any, key: str) -> str | None:
        if self._phase == "files":
            if key == "BACK":
                return "BACK"
            self._on_key_files(ctx, key)
        elif self._phase == "analyzing":
            if key == "BACK":
                self._running = False
                self._phase = "files"
        elif self._phase == "network_select":
            self._on_key_network_select(ctx, key)
        elif self._phase == "wordlist":
            self._on_key_wordlist(ctx, key)
        elif self._phase == "cracking":
            self._on_key_cracking(ctx, key)
        else:  # results
            self._on_key_results(ctx, key)
        return None

    # ------------------------------------------------------------------
    # Public parse helpers (tested directly)
    # ------------------------------------------------------------------

    def _build_crack_argv(self, cap: str, wordlist: str, bssid: str | None) -> list[str]:
        argv = ["aircrack-ng", "-w", wordlist]
        if bssid:
            argv += ["-b", bssid]
        argv.append(cap)
        return argv

    def _parse_progress(self, line: str) -> tuple[int, str]:
        m = _RE_PROGRESS.search(line)
        if not m:
            return 0, ""
        keys = int(m.group(1).replace(",", ""))
        speed = m.group(2).strip()
        return keys, speed

    def _parse_key_found(self, line: str) -> str | None:
        m = _RE_KEY_FOUND.search(line)
        return m.group(1) if m else None

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------

    def _scan_targets(self) -> list[dict]:
        found = []
        seen: set[str] = set()
        for hs_dir in _HANDSHAKE_DIRS:
            try:
                is_dir = hs_dir.is_dir()
            except PermissionError:
                continue
            if not is_dir:
                continue
            for fpath in sorted(hs_dir.iterdir()):
                if not fpath.is_file():
                    continue
                if fpath.suffix.lower() not in (".cap", ".pcap"):
                    continue
                if str(fpath) in seen:
                    continue
                try:
                    size = fpath.stat().st_size
                except Exception:
                    size = 0
                if size <= 24:
                    continue
                seen.add(str(fpath))
                found.append({
                    "path": str(fpath),
                    "name": fpath.name,
                    "size_kb": size // 1024,
                })
        return found

    def _find_wordlists(self) -> list[Path]:
        candidates = [
            Path("/usr/share/wordlists/rockyou.txt"),
            Path("/usr/share/wordlists/rockyou.txt.gz"),
            Path("/usr/share/john/password.lst"),
            flint_home() / "loot" / "wordlists",
        ]
        found = []
        for p in candidates:
            try:
                if p.is_dir():
                    found.extend(sorted(p.glob("*.txt")) + sorted(p.glob("*.lst")))
                elif p.is_file():
                    found.append(p)
            except (PermissionError, OSError):
                continue
        return found

    def _list_networks(self, cap: str) -> list[dict]:
        try:
            rc, out = self._ctx.hal.sys_exec(["aircrack-ng", cap])
            clean = _RE_ANSI.sub("", out)
            nets = []
            for line in clean.splitlines():
                m = _RE_NET.match(line)
                if m and int(m.group(4)) > 0:
                    nets.append({
                        "bssid": m.group(1),
                        "essid": m.group(2).strip(),
                        "enc": m.group(3),
                        "hs_count": int(m.group(4)),
                    })
            return nets
        except Exception:
            return []

    # ------------------------------------------------------------------
    # Table builders
    # ------------------------------------------------------------------

    def _build_file_table(self) -> ScrollableTable:
        tbl = ScrollableTable(
            columns=[tr('File'), tr('KB')],
            col_widths=[280, 36],
        )
        tbl.rows = [[t["name"][:34], str(t["size_kb"])] for t in self._targets]
        return tbl

    def _build_wordlist_table(self) -> ScrollableTable:
        tbl = ScrollableTable(
            columns=[tr('Wordlist'), tr('KB')],
            col_widths=[280, 36],
        )
        tbl.rows = []
        for p in self._wordlists:
            try:
                kb = str(p.stat().st_size // 1024)
            except Exception:
                kb = "?"
            tbl.rows.append([p.name[:34], kb])
        return tbl

    def _build_net_table(self) -> ScrollableTable:
        tbl = ScrollableTable(
            columns=[tr('ESSID'), tr('BSSID'), tr('HS')],
            col_widths=[100, 162, 34],
        )
        tbl.rows = [
            [n["essid"][:13], n["bssid"], str(n["hs_count"])]
            for n in self._networks
        ]
        return tbl

    # ------------------------------------------------------------------
    # Key handlers
    # ------------------------------------------------------------------

    def _on_key_files(self, ctx: Any, key: str) -> None:
        if key == "BACK":
            return
        if not self._targets:
            return
        if key == "UP":
            self._selected_idx = max(0, self._selected_idx - 1)
            if self._file_table:
                self._file_table.on_key("UP")
        elif key == "DOWN":
            self._selected_idx = min(len(self._targets) - 1, self._selected_idx + 1)
            if self._file_table:
                self._file_table.on_key("DOWN")
        elif key == "OK":
            t = self._targets[self._selected_idx]
            self._target_path = t["path"]
            self._status = N_("Analyzing...")
            self._phase = "analyzing"
            threading.Thread(target=self._analyze_worker, daemon=True).start()

    def _analyze_worker(self) -> None:
        if not self._target_path:
            self._phase = "files"
            return
        try:
            networks = self._list_networks(self._target_path)
        except Exception as e:
            self._status = tr("Error: {error}").format(error=e)
            self._phase = "files"
            return
        if self._phase != "analyzing":
            return  # cancelled via BACK
        if not networks:
            self._status = N_("No valid handshake in file")
            self._phase = "files"
            return
        self._networks = networks
        if len(networks) == 1:
            self._bssid = networks[0]["bssid"]
            self._phase = "wordlist"
            self._selected_idx = 0
            self._wl_table = self._build_wordlist_table()
        else:
            self._phase = "network_select"
            self._selected_idx = 0
            self._net_table = self._build_net_table()

    def _on_key_network_select(self, ctx: Any, key: str) -> None:
        if key == "BACK":
            self._phase = "files"
            self._selected_idx = 0
            return
        if key == "UP":
            self._selected_idx = max(0, self._selected_idx - 1)
            if self._net_table:
                self._net_table.on_key("UP")
        elif key == "DOWN":
            self._selected_idx = min(len(self._networks) - 1, self._selected_idx + 1)
            if self._net_table:
                self._net_table.on_key("DOWN")
        elif key == "OK" and self._networks:
            self._bssid = self._networks[self._selected_idx]["bssid"]
            self._phase = "wordlist"
            self._selected_idx = 0
            self._wl_table = self._build_wordlist_table()

    def _on_key_wordlist(self, ctx: Any, key: str) -> None:
        if key == "BACK":
            self._phase = "files"
            self._selected_idx = 0
            return
        if key == "UP":
            self._selected_idx = max(0, self._selected_idx - 1)
            if self._wl_table:
                self._wl_table.on_key("UP")
        elif key == "DOWN":
            self._selected_idx = min(len(self._wordlists) - 1, self._selected_idx + 1)
            if self._wl_table:
                self._wl_table.on_key("DOWN")
        elif key == "OK" and self._wordlists:
            self._wordlist_path = str(self._wordlists[self._selected_idx])
            self._start_crack()

    def _on_key_cracking(self, ctx: Any, key: str) -> None:
        if key in ("OK", "TAB", "BACK"):
            self._running = False  # stop_flag triggers sys_spawn to kill the proc
            with self._lock:
                self._status = N_("Stopped")
            self._phase = "results"

    def _on_key_results(self, ctx: Any, key: str) -> None:
        if key in ("OK", "BACK"):
            self._phase = "files"
            self._selected_idx = 0
            self._loot_saved = False
            self._targets = self._scan_targets()
            self._file_table = self._build_file_table()
            self._status = f"{len(self._targets)} target(s) found"

    # ------------------------------------------------------------------
    # Cracking
    # ------------------------------------------------------------------

    def _start_crack(self) -> None:
        self._phase = "cracking"
        self._running = True
        self._error = None
        self._found_key = ""
        self._loot_saved = False
        self._keys_tested = 0
        self._speed = ""
        self._elapsed = 0
        self._status = N_("Starting aircrack-ng...")
        threading.Thread(target=self._crack_worker, daemon=True).start()

    def _crack_worker(self) -> None:
        import time

        if not self._target_path or not self._wordlist_path:
            with self._lock:
                self._status = N_("Missing target or wordlist")
                self._running = False
                self._phase = "results"
            return

        argv = self._build_crack_argv(self._target_path, self._wordlist_path, self._bssid)
        start = time.monotonic()

        try:
            def _on_line(line: str) -> None:
                line = line.rstrip()
                with self._lock:
                    self._elapsed = int(time.monotonic() - start)
                key = self._parse_key_found(line)
                if key:
                    with self._lock:
                        self._found_key = key
                        self._status = N_("KEY FOUND!")
                    self._running = False
                    return
                keys, speed = self._parse_progress(line)
                if keys:
                    with self._lock:
                        self._keys_tested = keys
                        self._speed = speed
                        self._status = N_("Cracking...")

            self._ctx.hal.sys_spawn(argv, _on_line, lambda: not self._running)
        except Exception as exc:
            with self._lock:
                self._error = str(exc)[:40]
        finally:
            self._running = False
            with self._lock:
                self._elapsed = int(time.monotonic() - start)
                if self._phase == "cracking":
                    self._phase = "results"
                    if not self._found_key and not self._error:
                        self._status = N_("Not found")

    # ------------------------------------------------------------------
    # Rendering helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _display_status(status: str) -> str:
        match = re.fullmatch(r"(\d+) target\(s\) found", status)
        if match:
            count = int(match.group(1))
            return ntr("1 target found", "{n} targets found", count).format(n=count)
        return tr(status)

    def _render_header(self, c: ScaledDraw, img, title: str, _t: Theme) -> None:
        font = _default_font(_t.font_size_xs)
        c.rectangle([(0, 0), (img.width, _HEADER_H)], fill=_t.status_bg)
        c.text((_PAD_X, 3), title, fill=_t.accent, font=font)
        c.line([(0, _HEADER_H), (img.width, _HEADER_H)], fill=_t.muted)

    def _content_rect(self, img) -> tuple[int, int, int, int]:
        x = _PAD_X
        y = _HEADER_H + _PAD_Y
        w = img.width - _PAD_X * 2
        h = img.height - _HEADER_H - _PAD_Y - HINT_H - _PAD_Y
        return x, y, w, h

    def _render_files(self, c: ScaledDraw, img, _t: Theme) -> None:
        self._render_header(c, img, tr('WPA CRACK'), _t)
        font = _default_font(_t.font_size_xs)
        x, y, w, h = self._content_rect(img)

        if not self._targets:
            c.text((_PAD_X, y + 4), self._display_status(self._status), fill=_t.muted, font=font)
            render_key_hints(c, img, [("ESC", tr('Exit'))], text_color=_t.muted)
            return

        c.text((_PAD_X, y), self._display_status(self._status), fill=_t.muted, font=font)
        y += 12

        if self._file_table:
            self._file_table.render(c, img, (_PAD_X, y, img.width - _PAD_X * 2, h - 12))

        render_key_hints(c, img, [("OK", tr('Select')), ("▲▼", tr('Move')), ("ESC", tr('Exit'))], text_color=_t.muted)

    def _render_analyzing(self, c: ScaledDraw, img, _t: Theme) -> None:
        self._render_header(c, img, tr('WPA CRACK'), _t)
        font = _default_font(_t.font_size_xs)
        y = _HEADER_H + _PAD_Y + 4
        c.text((_PAD_X, y), self._display_status(self._status), fill=INFO, font=font)
        render_key_hints(c, img, [("ESC", tr('Cancel'))], text_color=_t.muted)

    def _render_network_select(self, c: ScaledDraw, img, _t: Theme) -> None:
        self._render_header(c, img, tr('SELECT NETWORK'), _t)
        font = _default_font(_t.font_size_xs)
        x, y, w, h = self._content_rect(img)
        count = len(self._networks)
        c.text(
            (_PAD_X, y),
            ntr("1 network found", "{n} networks found", count).format(n=count),
            fill=_t.muted,
            font=font,
        )
        y += 12

        if self._net_table:
            self._net_table.render(c, img, (_PAD_X, y, img.width - _PAD_X * 2, h - 12))

        render_key_hints(c, img, [("OK", tr('Select')), ("▲▼", tr('Move')), ("ESC", tr('Back'))], text_color=_t.muted)

    def _render_wordlist(self, c: ScaledDraw, img, _t: Theme) -> None:
        self._render_header(c, img, tr('WORDLIST'), _t)
        font = _default_font(_t.font_size_xs)
        x, y, w, h = self._content_rect(img)

        if self._target_path:
            name = Path(self._target_path).name[:36]
            c.text((_PAD_X, y), name, fill=WARNING, font=font)
            y += 12

        if not self._wordlists:
            c.text((_PAD_X, y), tr('No wordlists found'), fill=ERROR, font=font)
            render_key_hints(c, img, [("ESC", tr('Back'))], text_color=_t.muted)
            return

        if self._wl_table:
            self._wl_table.render(c, img, (_PAD_X, y, img.width - _PAD_X * 2, h - 12))

        render_key_hints(c, img, [("OK", tr('Start')), ("▲▼", tr('Move')), ("ESC", tr('Back'))], text_color=_t.muted)

    def _render_cracking(self, c: ScaledDraw, img, _t: Theme) -> None:
        self._render_header(c, img, tr('WPA CRACK'), _t)
        font = _default_font(_t.font_size_xs)
        y = _HEADER_H + _PAD_Y + 4

        with self._lock:
            status = self._status
            tested = self._keys_tested
            speed = self._speed
            elapsed = self._elapsed
            err = self._error

        if err:
            c.text((_PAD_X, y), tr('ERR: {err}').format(err=err), fill=ERROR, font=font)
            render_key_hints(c, img, [("ESC", tr('Back'))], text_color=_t.muted)
            return

        c.text(
            (_PAD_X, y),
            tr('● {status}').format(status=self._display_status(status)),
            fill=INFO,
            font=font,
        )
        y += 14
        c.line([(_PAD_X, y), (img.width - _PAD_X, y)], fill=_t.muted)
        y += 4

        c.text((_PAD_X, y), tr('Time:  {value_0}').format(value_0=_fmt_elapsed(elapsed)), fill=_t.fg, font=font)
        y += 12
        c.text((_PAD_X, y), tr('Keys:  {value_0}').format(value_0=_fmt_keys(tested)), fill=_t.muted, font=font)
        y += 12
        if speed:
            c.text((_PAD_X, y), tr('Speed: {value_0}').format(value_0=speed[:20]), fill=_t.muted, font=font)
            y += 12

        render_key_hints(c, img, [("OK", tr('Stop')), ("ESC", tr('Stop'))], text_color=_t.muted)

    def _render_results(self, c: ScaledDraw, img, _t: Theme) -> None:
        self._render_header(c, img, tr('WPA CRACK'), _t)
        font = _default_font(_t.font_size_xs)
        y = _HEADER_H + _PAD_Y + 4

        with self._lock:
            found = self._found_key
            status = self._status
            tested = self._keys_tested
            elapsed = self._elapsed

        if found:
            c.text((_PAD_X, y), tr('KEY FOUND!'), fill=SUCCESS, font=font)
            y += 14
            c.text((_PAD_X, y), found[:40], fill=SUCCESS, font=font)
            y += 14
        else:
            c.text((_PAD_X, y), self._display_status(status), fill=WARNING, font=font)
            y += 14

        c.line([(_PAD_X, y), (img.width - _PAD_X, y)], fill=_t.muted)
        y += 4
        c.text((_PAD_X, y), tr('Keys: {value_0}  Time: {value_1}').format(value_0=_fmt_keys(tested), value_1=_fmt_elapsed(elapsed)), fill=_t.muted, font=font)

        if found and not self._loot_saved:
            self._save_loot()
            self._loot_saved = True

        render_key_hints(c, img, [("OK", tr('Back')), ("ESC", tr('Back'))], text_color=_t.muted)

    # ------------------------------------------------------------------
    # Loot export
    # ------------------------------------------------------------------

    def _save_loot(self) -> None:
        if not self._found_key or not self._target_path:
            return
        try:
            _LOOT_DIR.mkdir(parents=True, exist_ok=True)
            from datetime import datetime
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            out = _LOOT_DIR / f"cracked_{ts}.txt"
            out.write_text(
                f"Target: {self._target_path}\n"
                f"Key: {self._found_key}\n"
                f"Date: {datetime.now().isoformat()}\n"
            )
        except Exception:
            pass
