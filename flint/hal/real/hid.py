import re
import time
from pathlib import Path
from typing import Callable

from flint.core.errors import FlintHWUnavailableError
from flint.hal.ports import HidPort
from flint.hal.real._privileged import helper

ExecFn = Callable[[list[str]], tuple[int, str]]

_HEX4_RE = re.compile(r"^[0-9a-fA-F]{4}$")
_STRING_RE = re.compile(r"^[\x20-\x7e]{1,32}$")

_HID_DEVICE = "/dev/hidg0"
_GADGET_DIR = "/sys/kernel/config/usb_gadget/flint-hid"

# A dwc2 gadget can get its USB link stuck in suspend (DSTS.SUSPSTS=1) even
# with a genuine host attached — confirmed on a real CardputerZero (kernel
# 6.18, 2026-12-08): usb_ep_queue kept returning -EAGAIN (BlockingIOError in
# Python) indefinitely. This is a known, unresolved dwc2 issue, not a flint
# bug — see https://lore.kernel.org/all/20201226004627.657ba339@gmail.com/T/
# — so there is no in-kernel state to poll for instead of retrying.
_WRITE_RETRIES = 3
_WRITE_RETRY_DELAY_S = 0.05
_RESUME_DELAY_S = 0.3

# USB HID usage IDs (US layout). Each value is (modifier_bits, keycode) —
# modifier_bits is 0 for a plain key, or the HID modifier byte bit(s) needed
# for a shifted/typed character (e.g. "!" needs LEFT SHIFT + "1"'s keycode).
_LEFT_SHIFT = 0x02
_LEFT_CTRL = 0x01
_LEFT_ALT = 0x04
_LEFT_GUI = 0x08

_LETTERS = {chr(c): (0x00, 0x04 + (c - ord("a"))) for c in range(ord("a"), ord("z") + 1)}
_LETTERS_UPPER = {chr(c): (_LEFT_SHIFT, 0x04 + (c - ord("A"))) for c in range(ord("A"), ord("Z") + 1)}

# Digits: '1'..'9' -> 0x1E..0x26, '0' -> 0x27
_DIGITS = {str(n): (0x00, 0x1E + (n - 1) if n != 0 else 0x27) for n in range(0, 10)}
_DIGITS_SHIFTED = {  # top-row shifted symbols
    "!": (_LEFT_SHIFT, 0x1E), "@": (_LEFT_SHIFT, 0x1F), "#": (_LEFT_SHIFT, 0x20),
    "$": (_LEFT_SHIFT, 0x21), "%": (_LEFT_SHIFT, 0x22), "^": (_LEFT_SHIFT, 0x23),
    "&": (_LEFT_SHIFT, 0x24), "*": (_LEFT_SHIFT, 0x25), "(": (_LEFT_SHIFT, 0x26),
    ")": (_LEFT_SHIFT, 0x27),
}

_PUNCTUATION = {
    "-": (0x00, 0x2D), "_": (_LEFT_SHIFT, 0x2D),
    "=": (0x00, 0x2E), "+": (_LEFT_SHIFT, 0x2E),
    "[": (0x00, 0x2F), "{": (_LEFT_SHIFT, 0x2F),
    "]": (0x00, 0x30), "}": (_LEFT_SHIFT, 0x30),
    "\\": (0x00, 0x31), "|": (_LEFT_SHIFT, 0x31),
    ";": (0x00, 0x33), ":": (_LEFT_SHIFT, 0x33),
    "'": (0x00, 0x34), '"': (_LEFT_SHIFT, 0x34),
    "`": (0x00, 0x35), "~": (_LEFT_SHIFT, 0x35),
    ",": (0x00, 0x36), "<": (_LEFT_SHIFT, 0x36),
    ".": (0x00, 0x37), ">": (_LEFT_SHIFT, 0x37),
    "/": (0x00, 0x38), "?": (_LEFT_SHIFT, 0x38),
}

_NAMED_KEYS = {
    " ": (0x00, 0x2C), "SPACE": (0x00, 0x2C),
    "ENTER": (0x00, 0x28), "\n": (0x00, 0x28),
    "TAB": (0x00, 0x2B), "\t": (0x00, 0x2B),
    "BACKSPACE": (0x00, 0x2A),
    "ESC": (0x00, 0x29), "ESCAPE": (0x00, 0x29),
    "DELETE": (0x00, 0x4C),
    "INSERT": (0x00, 0x49),
    "HOME": (0x00, 0x4A),
    "END": (0x00, 0x4D),
    "PAGEUP": (0x00, 0x4B),
    "PAGEDOWN": (0x00, 0x4E),
    "CAPSLOCK": (0x00, 0x39),
    "UP": (0x00, 0x52), "UPARROW": (0x00, 0x52),
    "DOWN": (0x00, 0x51), "DOWNARROW": (0x00, 0x51),
    "LEFT": (0x00, 0x50), "LEFTARROW": (0x00, 0x50),
    "RIGHT": (0x00, 0x4F), "RIGHTARROW": (0x00, 0x4F),
    **{f"F{n}": (0x00, 0x3A + (n - 1)) for n in range(1, 13)},  # F1..F12 -> 0x3A..0x45
}

_MODIFIER_KEYWORDS = {
    "GUI": _LEFT_GUI, "WINDOWS": _LEFT_GUI, "COMMAND": _LEFT_GUI,
    "CTRL": _LEFT_CTRL, "CONTROL": _LEFT_CTRL,
    "ALT": _LEFT_ALT,
    "SHIFT": _LEFT_SHIFT,
}

_CHAR_TABLE: dict[str, tuple[int, int]] = {
    **_LETTERS, **_LETTERS_UPPER, **_DIGITS, **_DIGITS_SHIFTED, **_PUNCTUATION,
}

_KEY_RELEASE = bytes(8)  # 8 zero bytes = all keys released


class RealHidHAL(HidPort):
    def __init__(self, exec_fn: ExecFn | None = None) -> None:
        self._exec = exec_fn

    def inject(self, script: str, layout: str = "us") -> None:
        if layout != "us":
            raise NotImplementedError(f"hid_inject: only 'us' is supported, got {layout!r}")
        if not script:
            return
        dev = open(_HID_DEVICE, "wb")
        rebound = False
        try:
            for line in script.splitlines():
                stripped = line.strip()
                for attempt in range(_WRITE_RETRIES):
                    try:
                        self._exec_line(dev, stripped)
                        break
                    except BlockingIOError:
                        if attempt + 1 < _WRITE_RETRIES:
                            time.sleep(_WRITE_RETRY_DELAY_S)
                            continue
                        if rebound:
                            raise
                        rebound = True
                        dev.close()
                        self._recover_suspended_link()
                        dev = open(_HID_DEVICE, "wb")
                        self._exec_line(dev, stripped)  # let a repeat failure propagate
                        break
        finally:
            dev.close()

    def _recover_suspended_link(self) -> None:
        """One best-effort recovery attempt for a dwc2 gadget stuck in USB
        suspend (see the module docstring constants above for the real-
        hardware finding this responds to). Re-applies the gadget's own
        current identity through the flint-hid-gadget setuid helper
        (ADR-0032), which unbinds and rebinds the UDC — forcing the host to
        re-enumerate is the community-reported workaround for this dwc2
        issue; there is no confirmed in-kernel fix to wait for instead."""
        try:
            self.configure_gadget(*self._read_gadget_identity())
        except (OSError, FlintHWUnavailableError, ValueError):
            return  # best-effort; the caller's own retry surfaces the real error
        time.sleep(_RESUME_DELAY_S)

    def _read_gadget_identity(self) -> tuple[str, str, str, str]:
        base = Path(_GADGET_DIR)
        manufacturer = (base / "strings/0x409/manufacturer").read_text().strip()
        product = (base / "strings/0x409/product").read_text().strip()
        vid = (base / "idVendor").read_text().strip().removeprefix("0x")
        pid = (base / "idProduct").read_text().strip().removeprefix("0x")
        return manufacturer, product, vid, pid

    def _exec_line(self, dev, line: str) -> None:
        if not line or line.startswith("REM"):
            return

        if line.startswith("DELAY "):
            time.sleep(int(line.split(None, 1)[1]) / 1000.0)
            return

        if line.startswith("STRING "):
            for ch in line[7:]:
                self._send(dev, *self._lookup_char(ch))
            return

        self._send(dev, *self._lookup_line(line))

    def _lookup_char(self, ch: str) -> tuple[int, int]:
        return _CHAR_TABLE.get(ch, (0x00, 0x00))

    def _lookup_line(self, line: str) -> tuple[int, int]:
        """A non-STRING line is one or more space-separated tokens: zero or
        more modifier keywords, then exactly one key token."""
        tokens = line.split()
        modifiers = 0
        keycode = 0x00
        for tok in tokens:
            mod = _MODIFIER_KEYWORDS.get(tok.upper())
            if mod is not None:
                modifiers |= mod
                continue
            named = _NAMED_KEYS.get(tok.upper())
            if named is not None:
                keycode = named[1]
                continue
            if len(tok) == 1:
                char_mods, char_code = self._lookup_char(tok)
                modifiers |= char_mods
                keycode = char_code
        return modifiers, keycode

    def _send(self, dev, modifiers: int, keycode: int) -> None:
        if modifiers == 0 and keycode == 0:
            return
        press = bytes([modifiers, 0x00, keycode, 0, 0, 0, 0, 0])
        dev.write(press)
        dev.flush()
        dev.write(_KEY_RELEASE)
        dev.flush()

    def configure_gadget(self, manufacturer: str, product: str, vid: str, pid: str) -> None:
        """Reconfigure the live USB HID gadget's identity via the setuid
        flint-hid-gadget helper (ADR-0032) and persist it for the next boot.

        Validated here too, defense in depth — the helper itself rejects
        anything outside this allowlist before touching configfs.
        """
        if not _STRING_RE.match(manufacturer):
            raise ValueError(f"invalid manufacturer string: {manufacturer!r}")
        if not _STRING_RE.match(product):
            raise ValueError(f"invalid product string: {product!r}")
        if not _HEX4_RE.match(vid):
            raise ValueError(f"invalid vid (expected 4 hex digits): {vid!r}")
        if not _HEX4_RE.match(pid):
            raise ValueError(f"invalid pid (expected 4 hex digits): {pid!r}")
        if self._exec is None:
            raise FlintHWUnavailableError("no exec function available to run flint-hid-gadget")
        code, out = self._exec([helper("flint-hid-gadget"), manufacturer, product, vid, pid])
        if code != 0:
            raise FlintHWUnavailableError(f"flint-hid-gadget failed: {out.strip()}")

    def bind_gadget(self) -> None:
        """Bind the boot-created, inert USB HID gadget to the UDC (ADR-0041).
        Tolerant of "no UDC present" (Host/Slave switch in Host mode) — same
        WARN-and-succeed behavior as the boot service used to have."""
        if self._exec is None:
            raise FlintHWUnavailableError("no exec function available to run flint-hid-gadget")
        code, out = self._exec([helper("flint-hid-gadget"), "--bind"])
        if code != 0:
            raise FlintHWUnavailableError(f"flint-hid-gadget --bind failed: {out.strip()}")

    def unbind_gadget(self) -> None:
        """Unbind the USB HID gadget from the UDC, freeing it for stock USB
        behavior (e.g. ADB) while BadKB is not in use (ADR-0041)."""
        if self._exec is None:
            raise FlintHWUnavailableError("no exec function available to run flint-hid-gadget")
        code, out = self._exec([helper("flint-hid-gadget"), "--unbind"])
        if code != 0:
            raise FlintHWUnavailableError(f"flint-hid-gadget --unbind failed: {out.strip()}")
