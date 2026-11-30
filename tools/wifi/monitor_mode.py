from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.ui.theme import Theme
from pixie.keys import KEY1
from pixie.screens.list_menu_screen import ListItem, ListMenuScreen

_MODES = ["managed", "monitor"]
_MAX_ERR = 46


def _short(msg: str) -> str:
    line = (msg.strip().splitlines() or [""])[0]
    return line if len(line) <= _MAX_ERR else line[: _MAX_ERR - 1] + "…"


@dataclass
class _IfaceItem(ListItem):
    """List row that remembers the real interface name (label is display text)."""
    name: str = ""


@flint_tool
class MonitorModeTool:
    id = "monitor_mode"
    name = "Monitor Mode"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi
    help_text = """\
# Monitor Mode
Switch a monitor-capable Wi-Fi adapter between managed and monitor mode.

# Controls
▲▼      Select adapter
OK      Switch mode
◄ ►     Switch mode
4       Detect: refresh the adapter list
ESC     Exit
"""

    def __init__(self) -> None:
        self._ctx: Any = None
        self._lock = threading.Lock()
        self._pending: list[tuple[str, Any]] = []
        self._closed = False
        self._busy = False
        self._items: list[ListItem] | None = None
        self._screen: ListMenuScreen = self._placeholder("Detecting...")

    # ------------------------------------------------------------------
    # state accessors (also used by tests)
    # ------------------------------------------------------------------

    @property
    def rows(self) -> list[ListItem] | None:
        """Rows currently shown, or None while the first scan is running."""
        return self._items

    @property
    def busy(self) -> bool:
        return self._busy

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------

    def init(self, ctx) -> None:
        self._ctx = ctx
        self._closed = False
        self._busy = False
        self._items = None
        self._screen = self._placeholder("Detecting...", ctx=ctx)
        self._start_load()

    def deinit(self, ctx) -> None:
        self._closed = True

    # ------------------------------------------------------------------
    # workers (never touch UI state — they only post results)
    # ------------------------------------------------------------------

    def _post(self, kind: str, payload: Any) -> None:
        with self._lock:
            if not self._closed:
                self._pending.append((kind, payload))

    def _start_load(self) -> None:
        self._busy = True
        threading.Thread(target=self._load_worker, args=(self._ctx,), daemon=True).start()

    def _load_worker(self, ctx) -> None:
        try:
            self._post("loaded", ctx.hal.wifi_interfaces())
        except Exception as exc:
            self._post("load_error", str(exc))

    def _switch_worker(self, ctx, item: _IfaceItem, target: str, previous: str) -> None:
        try:
            if target == "monitor":
                ctx.hal.wifi_monitor_mode(item.name)
            else:
                ctx.hal.wifi_disable_monitor_mode(item.name)
        except Exception as exc:
            self._post("switch", (item, previous, _short(str(exc))))
        else:
            self._post("switch", (item, target, None))

    # ------------------------------------------------------------------
    # main-thread state updates
    # ------------------------------------------------------------------

    def _drain(self) -> None:
        with self._lock:
            pending, self._pending = self._pending, []
        for kind, payload in pending:
            if kind == "loaded":
                self._apply_loaded(payload)
            elif kind == "load_error":
                self._set_rows([ListItem(label="Error", sublabel=_short(payload))])
                self._busy = False
            elif kind == "switch":
                item, mode, err = payload
                item.value = mode
                item.sublabel = err
                self._busy = False

    def _apply_loaded(self, ifaces: list[dict]) -> None:
        if not ifaces:
            self._set_rows([ListItem(
                label="No adapter",
                sublabel="No monitor-capable Wi-Fi adapter found",
            )])
        else:
            self._set_rows([self._make_item(i) for i in ifaces])
        self._busy = False

    def _make_item(self, iface: dict) -> _IfaceItem:
        item = _IfaceItem(
            label=f"{iface['name']} USB" if iface.get("usb") else iface["name"],
            name=iface["name"],
            choices=list(_MODES),
            value=iface["mode"],
        )
        item.on_change = lambda value, it=item: self._on_mode_change(it, value)
        return item

    def _set_rows(self, items: list[ListItem]) -> None:
        self._items = items
        self._screen = ListMenuScreen(
            items=items, on_select=lambda i: None, module_name="Monitor Mode",
            actions=["Detect"],          # key 4 (ADR-0022)
            slot_centers=self._ctx.capabilities.action_slot_centers,
            slot_key_labels=self._ctx.capabilities.action_slot_key_labels,
        )

    @staticmethod
    def _placeholder(text: str, ctx=None) -> ListMenuScreen:
        return ListMenuScreen(
            items=[ListItem(label=text)], on_select=lambda i: None, module_name="Monitor Mode",
            actions=["Detect"],          # key 4 (ADR-0022)
            slot_centers=ctx.capabilities.action_slot_centers if ctx is not None else None,
            slot_key_labels=ctx.capabilities.action_slot_key_labels if ctx is not None else None,
        )

    def _on_mode_change(self, item: _IfaceItem, target: str) -> None:
        previous = _MODES[1 - _MODES.index(target)]
        if self._busy or self._closed:
            item.value = previous  # one operation at a time
            return
        self._busy = True
        item.sublabel = "Switching..."
        threading.Thread(
            target=self._switch_worker,
            args=(self._ctx, item, target, previous),
            daemon=True,
        ).start()

    # ------------------------------------------------------------------
    # input / render
    # ------------------------------------------------------------------

    def on_key(self, ctx, key: str) -> str | None:
        self._drain()
        if key == "BACK":
            return "BACK"
        if key == KEY1:                 # slot 1: Detect (re-scan adapters)
            if not self._busy:
                self._screen = self._placeholder("Detecting...", ctx=ctx)
                self._items = None
                self._start_load()
            return None
        self._screen.on_key(key)
        return None

    def render(self, draw: ScaledDraw, img, theme=None) -> None:
        self._drain()
        self._screen.render(draw, img, theme if theme is not None else Theme())
