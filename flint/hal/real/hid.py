import time

from flint.hal.ports import HidPort

_HID_DEVICE = "/dev/hidg0"

# Ducky Script → HID usage-ID mapping (US layout subset)
_USAGE: dict[str, bytes] = {
    "a": bytes([0x00, 0x04]), "b": bytes([0x00, 0x05]), "c": bytes([0x00, 0x06]),
    "d": bytes([0x00, 0x07]), "e": bytes([0x00, 0x08]), "f": bytes([0x00, 0x09]),
    "g": bytes([0x00, 0x0A]), "h": bytes([0x00, 0x0B]), "i": bytes([0x00, 0x0C]),
    "j": bytes([0x00, 0x0D]), "k": bytes([0x00, 0x0E]), "l": bytes([0x00, 0x0F]),
    "m": bytes([0x00, 0x10]), "n": bytes([0x00, 0x11]), "o": bytes([0x00, 0x12]),
    "p": bytes([0x00, 0x13]), "q": bytes([0x00, 0x14]), "r": bytes([0x00, 0x15]),
    "s": bytes([0x00, 0x16]), "t": bytes([0x00, 0x17]), "u": bytes([0x00, 0x18]),
    "v": bytes([0x00, 0x19]), "w": bytes([0x00, 0x1A]), "x": bytes([0x00, 0x1B]),
    "y": bytes([0x00, 0x1C]), "z": bytes([0x00, 0x1D]),
    " ": bytes([0x00, 0x2C]),
    "\n": bytes([0x00, 0x28]), "\t": bytes([0x00, 0x2B]),
    "ENTER": bytes([0x00, 0x28]), "TAB": bytes([0x00, 0x2B]),
    "BACKSPACE": bytes([0x00, 0x2A]), "ESC": bytes([0x00, 0x29]),
    "GUI": bytes([0x08, 0x00]),   # Left GUI / Windows key modifier
    "CTRL": bytes([0x01, 0x00]),  # Left Ctrl modifier
    "ALT": bytes([0x04, 0x00]),   # Left Alt modifier
    "SHIFT": bytes([0x02, 0x00]), # Left Shift modifier
}

_KEY_RELEASE = bytes(8)  # 8 zero bytes = all keys released


class RealHidHAL(HidPort):
    def inject(self, script: str, layout: str = "us") -> None:
        if not script:
            return
        with open(_HID_DEVICE, "wb") as dev:
            for line in script.splitlines():
                self._exec_line(dev, line.strip(), layout)

    def _exec_line(self, dev, line: str, layout: str) -> None:
        if not line or line.startswith("REM"):
            return

        if line.startswith("DELAY "):
            ms = int(line.split(None, 1)[1])
            time.sleep(ms / 1000.0)
            return

        if line.startswith("STRING "):
            text = line[7:]
            for ch in text:
                self._press(dev, ch.lower())
            return

        # Single keyword (ENTER, TAB, BACKSPACE, ESC, GUI, etc.)
        self._press(dev, line)

    def _press(self, dev, key: str) -> None:
        report = _USAGE.get(key)
        if report is None:
            return
        # Report format: [modifier, reserved, key1, key2, key3, key4, key5, key6]
        if len(report) == 2 and report[1] != 0x00:
            # key code in second byte, modifier in first
            full = bytes([report[0], 0x00, report[1], 0, 0, 0, 0, 0])
        else:
            # pure modifier: first byte is modifier, no key code
            full = bytes([report[0], 0x00, 0, 0, 0, 0, 0, 0])
        dev.write(full)
        dev.flush()
        dev.write(_KEY_RELEASE)
        dev.flush()
