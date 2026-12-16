from __future__ import annotations

import time
from typing import TYPE_CHECKING

from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import BG_ELEVATED, EINK_PAPER, ERROR
from flint.ui.theme import Theme
from flint.gotchi.pet import render_pet
from flint.gotchi.runtime import CODEGOTCHI_RUNTIME
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, HEADER_H
from pixie.widgets.modal import Modal
from pixie.widgets.context_menu import ContextMenu
from pixie.widgets.scrollable_table import ScrollableTable
from flint.web import codegotchi as _codegotchi
from flint.web.runtime import RUNTIME as WEB_RUNTIME

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_TIER_NAMES = [N_("Egg"), N_("Chick"), N_("Claude"), N_("Legend")]
_TIER_XP_MAX = [100, 500, 2000, 9999]

_SCREENS = 4
_SCREEN_LABELS = [N_("Status"), N_("Sessions"), N_("Stats"), N_("Install")]

_PET_X = 56
_PAD_X = 12
_INFO_X = 120


@flint_tool
class CodeGotchiTool:
    id = "codegotchi"
    name = N_("CodeGotchi")
    category = N_("Tools")
    icon = chr(0xF1AE)
    help_text = N_("""\
Virtual hacking companion — keep it alive and level it up.

# Controls
OK          Feed / interact
ESC         Exit
""")

    def __init__(self) -> None:
        self._screen: int = 0
        self._frame: int = 0
        self._eink_mode: bool = False
        self._install_url: str = ""
        self._qr_img = None  # PIL Image | None, cached after first render of screen 2
        self._prev_tier: int = -1  # -1 = uninitialized; seeded on first render after stats load
        self._happy_until: float = 0.0
        self._last_tool_call_count: int = 0
        self._last_tool_time: float = 0.0
        self._approval_modal: Modal | None = None
        self._sessions_table: ScrollableTable = ScrollableTable(
            columns=[tr("CLIENT"), tr("CALLS"), tr("TIME")],
            col_widths=[156, 56, 60],
        )
        self._sessions_menu: ContextMenu | None = None
        self._sessions_selected_id: str = ""

    def init(self, ctx: "FlintContext") -> None:
        CODEGOTCHI_RUNTIME.start(ctx)
        self._eink_mode = ctx.hal.capabilities().display_refresh_interval_ms > 0

    def deinit(self, ctx: "FlintContext") -> None:
        self._install_url = ""
        self._qr_img = None
        self._prev_tier = -1
        self._happy_until = 0.0
        self._last_tool_call_count = 0
        self._last_tool_time = 0.0
        self._approval_modal = None
        self._sessions_table.rows = []
        self._sessions_table.scroll_offset = 0
        self._sessions_menu = None
        self._sessions_selected_id = ""
        self._eink_mode = False

    def _resolve_state(self, rt) -> str:
        now = time.monotonic()
        current_tool = rt.last_tool or ""
        current_tier = rt.tier

        if rt.approval_pending:
            state = "approval"
        else:
            current_count = rt.session_tool_calls
            if current_count > self._last_tool_call_count:
                self._last_tool_call_count = current_count
                if current_tool:
                    self._last_tool_time = now
            elif current_count < self._last_tool_call_count:
                self._last_tool_call_count = current_count  # session reset

            if self._prev_tier == -1:
                self._prev_tier = current_tier  # seed without triggering happy
            elif current_tier > self._prev_tier:
                self._prev_tier = current_tier
                self._happy_until = now + 2.0

            if now < self._happy_until:
                state = "happy"
            elif rt.connected and current_tool and (now - self._last_tool_time) < 3.0:
                state = "working"
            elif rt.connected and current_tool and rt.status == "thinking":
                state = "thinking"
            else:
                state = "idle"

        return state

    def render(self, c: ScaledDraw, img, theme: "Theme | None" = None) -> None:
        _t = theme or Theme()
        w, h = img.size
        font_sm = _default_font(_t.font_size_sm)
        font_base = _default_font(_t.font_size_md)

        _eink = getattr(_t, "eink", False)
        c.rectangle([0, 0, w, h], fill=_t.bg)
        draw_tool_header(c, img, tr(self.name), title_color=_t.fg, bg_color=_t.status_bg, eink=_eink)
        _label = tr(_SCREEN_LABELS[self._screen])
        try:
            _lw = int(c.textlength(_label, font=font_sm))
        except Exception:
            _lw = len(_label) * 6
        c.text((w - _lw - 4, 3), _label, font=font_sm, fill=EINK_PAPER if _eink else _t.muted)

        rt = CODEGOTCHI_RUNTIME
        rt.tick_approval_timeout()
        stats = rt.stats
        tier = rt.tier
        body_y = HEADER_H + (h - HEADER_H - HINT_H) // 2

        _state = self._resolve_state(rt)
        if self._screen != 1:
            render_pet(c, _PET_X, body_y, tier, self._frame, _state)  # type: ignore[arg-type]
        if not self._eink_mode:
            self._frame = (self._frame + 1) % 64

        if rt.approval_pending:
            self._ensure_approval_modal(rt)
            if self._approval_modal and self._approval_modal.active:
                self._approval_modal.render(c, img, theme=_t)
            return
        if self._approval_modal and self._approval_modal.active:
            self._approval_modal.dismiss()

        if self._sessions_menu and self._sessions_menu.active:
            self._sessions_menu.render(c, img, theme=_t)
        elif self._screen == 0:
            self._render_status(c, stats, rt, body_y, font_sm, font_base, _t)
        elif self._screen == 1:
            self._render_sessions(c, img, rt, body_y, font_sm, _t)
        elif self._screen == 2:
            self._render_stats(c, stats, tier, w, body_y, font_sm, font_base, _t)
        else:
            self._render_install(c, img, font_sm, font_base, _t)

        hints = [("◄ ►", tr("Screen")), ("ESC", tr("Exit"))]
        if self._screen == 0 and rt.error:
            hints.insert(0, ("OK", tr("Clear")))
        elif self._screen == 1:
            hints.insert(0, ("▲▼", tr("Scroll")))
            if rt.sessions_snapshot():
                hints.insert(0, ("OK", tr("Actions")))
        elif rt.connected:
            hints.insert(0, ("OK", tr("Stop")))
        else:
            hints.insert(0, ("OK", tr("Start")))
        render_key_hints(c, img, hints, text_color=_t.muted, eink=_eink)

    def _render_status(self, c, stats, rt, cy, font_sm, font_base, _t) -> None:
        err = rt.error
        if err:
            c.text((_INFO_X, cy - 28), tr("TCP ERROR:"), font=font_sm, fill=ERROR)
            c.text((_INFO_X, cy - 16), err[:32], font=font_sm, fill=ERROR)
        rows = [
            (tr("STATUS"), rt.status),
            (tr("TOOL"), rt.last_tool or "—"),
            (tr("SESSION"), tr("{n} calls").format(n=rt.session_tool_calls)),
            (tr("STREAK"), tr("{n} day{s}").format(n=stats.streak, s="s" if stats.streak != 1 else "")),
            (tr("CLIENT"), "Claude / OpenCode" if rt.connected else "—"),
        ]
        for i, (label, value) in enumerate(rows):
            y = cy - 24 + i * 14 + (16 if err else 0)
            c.text((_INFO_X, y), label, font=font_sm, fill=_t.muted)
            c.text((_INFO_X + 56, y), value, font=font_sm, fill=_t.fg)

    def _render_sessions(self, c: ScaledDraw, img, rt, body_y, font_sm, _t) -> None:
        sessions = rt.sessions_snapshot()
        rows = []
        for s in sessions:
            host = s.id.split(":")[0]
            client_label = f"{s.client}@{host}"
            if len(client_label) > 20:
                client_label = client_label[:19] + "…"
            time_label = tr("ended") if s.status == "ended" else s.elapsed_label()
            rows.append([client_label, str(s.tool_calls), time_label])
        self._sessions_table.rows = rows
        self._sessions_table.selected_index = self._sessions_table.scroll_offset

        w, h = img.width, img.height
        table_y = HEADER_H + 2
        table_h = h - HEADER_H - HINT_H - 2

        if not rows:
            c.text(
                (w // 2 - 30, body_y - 6),
                tr("No sessions"),
                font=font_sm,
                fill=_t.muted,
            )
            return

        self._sessions_table.render(c, img, rect=(0, table_y, w, table_h))

    def _render_stats(self, c, stats, tier, w, cy, font_sm, font_base, _t) -> None:
        xp = stats.lifetime_tool_calls
        xp_max = _TIER_XP_MAX[min(tier, 3)]
        rows = [
            (tr("TIER"), tr(_TIER_NAMES[tier])),
            (tr("XP"), f"{xp} / {xp_max}"),
            (tr("SESSIONS"), str(stats.lifetime_sessions)),
            (tr("STREAK"), tr("{n} day{s}").format(n=stats.streak, s="s" if stats.streak != 1 else "")),
        ]
        for i, (label, value) in enumerate(rows):
            y = cy - 24 + i * 14
            c.text((_INFO_X, y), label, font=font_sm, fill=_t.muted)
            c.text((_INFO_X + 56, y), value, font=font_sm, fill=_t.fg)

        bar_y = cy + 36
        bar_w = w - _INFO_X - _PAD_X
        c.rectangle([_INFO_X, bar_y, _INFO_X + bar_w, bar_y + 6], fill=BG_ELEVATED)
        xp_prev = [0, 100, 500, 2000][min(tier, 3)]
        if xp_max > xp_prev:
            fill_w = int(bar_w * min(xp - xp_prev, xp_max - xp_prev) / (xp_max - xp_prev))
            if fill_w > 0:
                c.rectangle([_INFO_X, bar_y, _INFO_X + fill_w, bar_y + 6], fill=_t.accent)

    def _ensure_approval_modal(self, rt) -> None:
        ctx_text = rt.approval_context
        if len(ctx_text) > 28:
            ctx_text = ctx_text[:25] + "..."
        if self._approval_modal is None or not self._approval_modal.active:
            self._approval_modal = Modal(
                tr("Permission Request"),
                ctx_text,
                confirm=tr("ALLOW"),
                cancel=tr("DENY"),
                on_result=lambda approved: rt.respond_approval(approved),
            )

    def _render_install(self, c, img, font_sm, font_base, _t) -> None:
        c.text((_INFO_X, HEADER_H + 8), tr("Install hooks on PC:"), font=font_sm, fill=_t.muted)
        if not self._install_url:
            hostname = _codegotchi.device_hostname()
            port = WEB_RUNTIME.port or 8080
            url = f"http://{hostname}.local:{port}/codegotchi/install.sh"
            self._install_url = url
            self._qr_img = self._make_qr(url)
        w = img.size[0]
        full_cmd = "curl " + self._install_url + " | bash"
        available_w = w - _INFO_X - _PAD_X
        y = HEADER_H + 24
        if c.textlength(full_cmd, font=font_sm) > available_w:
            remaining = full_cmd
            while remaining:
                for i in range(len(remaining), 0, -1):
                    if c.textlength(remaining[:i], font=font_sm) <= available_w:
                        c.text((_INFO_X, y), remaining[:i], font=font_sm, fill=_t.accent)
                        remaining = remaining[i:]
                        y += 12
                        break
                else:
                    c.text((_INFO_X, y), remaining, font=font_sm, fill=_t.accent)
                    break
        else:
            c.text((_INFO_X, y), full_cmd, font=font_sm, fill=_t.accent)
        qr_y = y + 14
        if self._qr_img is not None:
            img.paste(self._qr_img, (_INFO_X, qr_y))
        else:
            c.text((_INFO_X, qr_y), tr("(qrcode unavailable)"), font=font_sm, fill=_t.muted)

    def _make_qr(self, url: str):
        try:
            import qrcode
            from flint.display.image_utils import resize_nearest
            qr = qrcode.QRCode(box_size=2, border=1)
            qr.add_data(url)
            qr.make(fit=True)
            qr_img = qr.make_image(fill_color="white", back_color="black").convert("RGB")
            return resize_nearest(qr_img, (60, 60))
        except Exception:
            return None

    def on_key(self, ctx: "FlintContext", key: str) -> str | None:
        rt = CODEGOTCHI_RUNTIME
        if rt.approval_pending:
            self._ensure_approval_modal(rt)
            if self._approval_modal and self._approval_modal.active:
                self._approval_modal.on_key(key)
            return None
        if self._sessions_menu and self._sessions_menu.active:
            self._sessions_menu.on_key(key)
            return None
        if key == "OK":
            if self._screen == 0 and rt.error:
                with rt._lock:
                    rt._error = None
            elif self._screen == 1:
                sessions = rt.sessions_snapshot()
                idx = self._sessions_table.scroll_offset
                if 0 <= idx < len(sessions):
                    s = sessions[idx]
                    self._sessions_selected_id = s.id
                    host = s.id.split(":")[0]
                    title = f"{s.client}@{host}"[:26]
                    self._sessions_menu = ContextMenu(
                        title=title,
                        items=[tr("Dismiss")],
                        on_select=lambda label: self._on_session_action("Dismiss"),
                    )
            elif rt.connected:
                rt.stop()
            else:
                rt.start(ctx)
            return None
        if key in ("BACK", "LONG_BACK"):
            return "BACK"
        if key in ("RIGHT", "DOWN"):
            if self._screen == 1 and key == "DOWN":
                self._sessions_table.on_key("DOWN")
            else:
                self._screen = (self._screen + 1) % _SCREENS
        elif key in ("LEFT", "UP"):
            if self._screen == 1 and key == "UP":
                self._sessions_table.on_key("UP")
            else:
                self._screen = (self._screen - 1) % _SCREENS
        return None

    def _on_session_action(self, action: str) -> None:
        rt = CODEGOTCHI_RUNTIME
        if action == "Dismiss":
            rt.dismiss_session(self._sessions_selected_id)
