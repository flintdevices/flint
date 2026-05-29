import struct
import threading
import time
from pathlib import Path
from typing import Any

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT, ScaledDraw, _default_font
from flint.display.theme import ERROR, TEXT_MUTED, THEME, WARNING, SUCCESS, STONE_700, TEXT_SIZE

_HEADER_H = 18
_FOOTER_H = 14

_DATA_FILE = Path(__file__).parent / "data" / "tvbgone.ir"
_GAP_S = 0.205  # 205 ms between codes, matching Bruce


def _parse_ir_file(path: Path) -> list[dict[str, Any]]:
    codes: list[dict[str, Any]] = []
    current: dict[str, Any] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        key = key.strip()
        val = val.strip()
        if key == "name":
            if current:
                entry = _finalise(current)
                if entry:
                    codes.append(entry)
            current = {"name": val}
        elif key in ("type", "protocol", "address", "command", "frequency", "duty_cycle"):
            current[key] = val
        elif key == "data":
            current["data"] = val
    if current:
        entry = _finalise(current)
        if entry:
            codes.append(entry)
    return codes


def _finalise(c: dict[str, Any]) -> dict[str, Any] | None:
    if c.get("type") == "raw":
        try:
            timings = [int(x) for x in c["data"].split()]
        except (KeyError, ValueError):
            return None
        freq = int(float(c.get("frequency", "38000")))
        raw = _timings_to_bytes(timings)
        return {"name": c.get("name", "?"), "freq": freq, "data": raw}
    if c.get("type") == "parsed":
        return _encode_parsed(c)
    return None


def _timings_to_bytes(timings: list[int]) -> bytes:
    out = bytearray()
    for t in timings:
        out += struct.pack(">H", min(t, 65535))
    return bytes(out)


def _encode_parsed(c: dict[str, Any]) -> dict[str, Any] | None:
    protocol = c.get("protocol", "").upper()
    try:
        addr = int(c["address"].split()[0], 16)
        cmd = int(c["command"].split()[0], 16)
    except (KeyError, ValueError, IndexError):
        return None

    if protocol == "NEC":
        timings = _encode_nec(addr, cmd)
        freq = 38000
    elif protocol == "NECEXT":
        addr2 = int(c["address"].split()[1], 16) if len(c["address"].split()) > 1 else 0
        timings = _encode_nec_ext(addr, addr2, cmd)
        freq = 38000
    elif protocol == "SAMSUNG32":
        timings = _encode_samsung32(addr, cmd)
        freq = 38000
    elif protocol == "RC5":
        timings = _encode_rc5(addr, cmd)
        freq = 36000
    elif protocol == "RC6":
        timings = _encode_rc6(addr, cmd)
        freq = 36000
    elif protocol == "SIRC":
        timings = _encode_sirc(addr, cmd)
        freq = 40000
    else:
        return None

    return {"name": c.get("name", "?"), "freq": freq, "data": _timings_to_bytes(timings)}


# --- Protocol encoders (pulse = mark, gap = space, in µs) ---

def _encode_nec(addr: int, cmd: int) -> list[int]:
    bits = _nec_bits(addr, addr ^ 0xFF, cmd, cmd ^ 0xFF)
    return [9000, 4500] + bits + [562]


def _encode_nec_ext(addr: int, addr_hi: int, cmd: int) -> list[int]:
    bits = _nec_bits(addr, addr_hi, cmd, cmd ^ 0xFF)
    return [9000, 4500] + bits + [562]


def _nec_bits(b0: int, b1: int, b2: int, b3: int) -> list[int]:
    out: list[int] = []
    for byte in (b0, b1, b2, b3):
        for i in range(8):
            if (byte >> i) & 1:
                out += [562, 1688]
            else:
                out += [562, 562]
    return out


def _encode_samsung32(addr: int, cmd: int) -> list[int]:
    bits: list[int] = []
    for byte in (addr, addr, cmd, cmd ^ 0xFF):
        for i in range(8):
            if (byte >> i) & 1:
                bits += [550, 1650]
            else:
                bits += [550, 550]
    return [4500, 4500] + bits + [550]


def _encode_rc5(addr: int, cmd: int) -> list[int]:
    unit = 889
    bits = [1, 1]  # start bits
    bits.append(0)  # toggle bit 0
    for i in range(4, -1, -1):
        bits.append((addr >> i) & 1)
    for i in range(5, -1, -1):
        bits.append((cmd >> i) & 1)
    return _biphase_encode(bits, unit)


def _encode_rc6(addr: int, cmd: int) -> list[int]:
    unit = 444
    leader = [2666, 889]
    start = [1]
    mode = [0, 0, 0]
    toggle = [0]
    addr_bits = [(addr >> (7 - i)) & 1 for i in range(8)]
    cmd_bits = [(cmd >> (7 - i)) & 1 for i in range(8)]
    bits = start + mode + toggle + addr_bits + cmd_bits
    return leader + _biphase_encode(bits, unit)


def _biphase_encode(bits: list[int], unit: int) -> list[int]:
    out: list[int] = []
    for b in bits:
        if b:
            out += [unit, unit]
        else:
            out += [unit, unit]
    # Manchester: 0 = space then mark, 1 = mark then space
    timings: list[int] = []
    for i, b in enumerate(bits):
        if b:
            timings += [unit, unit]
        else:
            timings += [unit, unit]
    # Proper Manchester encoding
    timings = []
    for b in bits:
        if b:
            timings.append(unit)   # mark
            timings.append(unit)   # space
        else:
            timings.append(unit)   # space (inverted)
            timings.append(unit)   # mark (inverted)
    return timings


def _encode_sirc(addr: int, cmd: int) -> list[int]:
    # SIRC-12: 7 command bits + 5 address bits
    start = [2400, 600]
    bits: list[int] = []
    for i in range(6, -1, -1):
        if (cmd >> i) & 1:
            bits += [1200, 600]
        else:
            bits += [600, 600]
    for i in range(4, -1, -1):
        if (addr >> i) & 1:
            bits += [1200, 600]
        else:
            bits += [600, 600]
    return start + bits


@flint_tool
class TvBGoneTool:
    id = "tvbgone"
    name = "TV-B-Gone"
    category = "IR"
    icon = ""  # fa-tv

    def __init__(self) -> None:
        self._codes: list[dict[str, Any]] = _parse_ir_file(_DATA_FILE)
        self._total = len(self._codes)
        self._index = 0
        self._running = False
        self._paused = False
        self._cancelled = False
        self._done = False
        self._error: str | None = None
        self._ctx: Any = None

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._index = 0
        self._running = False
        self._paused = False
        self._cancelled = False
        self._done = False
        self._error = None

    def deinit(self, ctx: Any) -> None:
        self._cancelled = True
        self._running = False

    def _worker(self) -> None:
        for i, code in enumerate(self._codes):
            if self._cancelled:
                break
            while self._paused and not self._cancelled:
                time.sleep(0.05)
            if self._cancelled:
                break
            self._index = i
            try:
                self._ctx.hal.ir_send(code["data"], code["freq"])
            except Exception as e:
                self._error = str(e)
                self._running = False
                return
            time.sleep(_GAP_S)
        self._running = False
        self._done = not self._cancelled

    def on_key(self, ctx: Any, key: str) -> None:
        if key == "OK":
            if not self._running:
                self._running = True
                self._paused = False
                self._cancelled = False
                self._done = False
                self._error = None
                self._index = 0
                threading.Thread(target=self._worker, daemon=True).start()
            else:
                self._paused = not self._paused
        elif key == "BACK":
            self._cancelled = True
            self._running = False

    def render(self, draw: ScaledDraw, img: Image.Image) -> None:
        t = THEME
        font = _default_font(TEXT_SIZE["sm"])
        font_xs = _default_font(TEXT_SIZE["xs"])

        # Header
        draw.text((t.padding_x, 4), "TV-B-GONE", fill=t.accent, font=font_xs)
        draw.line([(0, _HEADER_H), (DISPLAY_WIDTH, _HEADER_H)], fill=STONE_700, width=1)

        y = _HEADER_H + t.padding_y

        if self._error:
            draw.text((t.padding_x, y), f"ERROR: {self._error[:38]}", fill=ERROR, font=font)
            return

        if self._done:
            draw.text((t.padding_x, y), "ALL CODES SENT", fill=SUCCESS, font=font)
            draw.text((t.padding_x, y + 16), "[OK] RUN AGAIN", fill=TEXT_MUTED, font=font_xs)
            return

        if not self._running and not self._paused:
            draw.text((t.padding_x, y), "TV-B-GONE", fill=t.fg, font=font)
            draw.text((t.padding_x, y + 16), f"{self._total} CODES", fill=TEXT_MUTED, font=font_xs)
            draw.text((t.padding_x, y + 32), "[OK] START", fill=t.accent, font=font_xs)
            return

        pct = int((self._index / max(self._total, 1)) * 100)
        current_name = self._codes[self._index]["name"] if self._index < self._total else ""

        status = "PAUSED" if self._paused else "SENDING"
        status_color = WARNING if self._paused else t.accent
        draw.text((t.padding_x, y), status, fill=status_color, font=font)
        draw.text((t.padding_x, y + 16), f"{self._index + 1}/{self._total}  {pct}%", fill=t.fg, font=font_xs)
        draw.text((t.padding_x, y + 32), current_name[:32], fill=TEXT_MUTED, font=font_xs)

        bar_x = t.padding_x
        bar_y = y + 48
        bar_w = DISPLAY_WIDTH - t.padding_x * 2
        bar_h = 6
        draw.rectangle((bar_x, bar_y, bar_x + bar_w, bar_y + bar_h), fill=STONE_700)
        draw.rectangle((bar_x, bar_y, bar_x + int(bar_w * pct / 100), bar_y + bar_h), fill=t.accent)

        # Footer
        footer_y = DISPLAY_HEIGHT - _FOOTER_H
        draw.line([(0, footer_y), (DISPLAY_WIDTH, footer_y)], fill=STONE_700, width=1)
        hint_l = "[OK] PAUSE" if not self._paused else "[OK] RESUME"
        draw.text((t.padding_x, footer_y + 2), hint_l, fill=TEXT_MUTED, font=font_xs)
        draw.text((DISPLAY_WIDTH - 68, footer_y + 2), "[B] CANCEL", fill=TEXT_MUTED, font=font_xs)
