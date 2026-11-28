"""Universal remote catalogue: Flipper-style brute-force databases per device kind.

Each category maps remote-control buttons to a record name in a bundled ``.ir``
database. Pressing a button sends *every* code stored under that name, so one
press switches off (or mutes, ...) whatever device in the room understands any
of them. Layouts mirror the Flipper/Momentum universal remotes.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from pixie.widgets.button_pad import PadButton
from tools.ir._parser import entry_to_code, read_entries

_DIR = Path(__file__).parent / "data" / "universal"


@dataclass(frozen=True)
class Category:
    id: str
    title: str
    blurb: str
    file: str
    buttons: tuple[PadButton, ...]


def _b(record: str, label: str, glyph: str, col: int, row: int, **kw) -> PadButton:
    return PadButton(record, label, glyph, col, row, **kw)


_TV = (_b("Power", "POWER", "power", 0, 0), _b("Mute", "MUTE", "mute", 1, 0),
       _b("Ch_next", "CH+", "up", 0, 1), _b("Vol_up", "VOL+", "plus", 1, 1),
       _b("Ch_prev", "CH-", "down", 0, 2), _b("Vol_dn", "VOL-", "minus", 1, 2))

CATEGORIES: tuple[Category, ...] = (
    Category("tv", "TVs", "Power, volume, channel", "tv.ir", _TV),
    Category("projectors", "Projectors", "Power, volume, play", "projectors.ir", (
        _b("Power", "POWER", "power", 0, 0), _b("Mute", "MUTE", "mute", 1, 0),
        _b("Play", "PLAY", "play", 0, 1), _b("Vol_up", "VOL+", "plus", 1, 1),
        _b("Pause", "PAUSE", "pause", 0, 2), _b("Vol_dn", "VOL-", "minus", 1, 2))),
    Category("audio", "Audio players", "Speakers, receivers", "audio.ir", (
        _b("Power", "POWER", "power", 0, 0), _b("Mute", "MUTE", "mute", 1, 0),
        _b("Play", "PLAY", "play", 0, 1), _b("Vol_up", "VOL+", "plus", 1, 1),
        _b("Pause", "PAUSE", "pause", 0, 2), _b("Vol_dn", "VOL-", "minus", 1, 2),
        _b("Prev", "PREV", "prev", 0, 3), _b("Next", "NEXT", "next", 1, 3))),
    Category("bluray_dvd", "Blu-ray / DVD", "Disc players", "bluray_dvd.ir", (
        _b("Power", "POWER", "power", 0, 0), _b("Eject", "EJECT", "eject", 1, 0),
        _b("Play", "PLAY", "play", 0, 1), _b("Pause", "PAUSE", "pause", 1, 1),
        _b("Fast_ba", "REW", "rew", 0, 2), _b("Fast_fo", "FF", "ff", 1, 2),
        _b("Ok", "OK", "ok", 0, 3), _b("Subtitle", "SUBS", "text", 1, 3))),
    Category("ac", "Air conditioners", "Off, dry, cool, heat", "ac.ir", (
        _b("Off", "OFF", "power", 0, 0), _b("Dh", "DRY", "text", 1, 0),
        _b("Cool_hi", "COOL+", "text", 0, 1), _b("Heat_hi", "HEAT+", "text", 1, 1),
        _b("Cool_lo", "COOL-", "text", 0, 2), _b("Heat_lo", "HEAT-", "text", 1, 2))),
    Category("fans", "Fans", "Power, speed, timer", "fans.ir", (
        _b("Power", "POWER", "power", 0, 0), _b("Mode", "MODE", "mode", 1, 0),
        _b("Rotate", "SWING", "rotate", 0, 1), _b("Speed_up", "SPD+", "plus", 1, 1),
        _b("Timer", "TIMER", "timer", 0, 2), _b("Speed_dn", "SPD-", "minus", 1, 2))),
    Category("leds", "LED lights", "On/off, brightness, colour", "leds.ir", (
        _b("Power_on", "ON", "power", 0, 0), _b("Power_off", "OFF", "exit", 1, 0),
        _b("Brightness_up", "BRIGHT+", "plus", 0, 1), _b("Brightness_dn", "BRIGHT-", "minus", 1, 1),
        _b("Red", "RED", "dot", 0, 2, color=(255, 59, 92)),
        _b("Green", "GREEN", "dot", 1, 2, color=(0, 255, 157)),
        _b("Blue", "BLUE", "dot", 0, 3, color=(0, 150, 255)),
        _b("White", "WHITE", "dot", 1, 3, color=(232, 234, 242)))),
    Category("monitor", "Monitors", "Power, input, menu", "monitor.ir", (
        _b("POWER", "POWER", "power", 0, 0), _b("SOURCE", "INPUT", "input", 1, 0),
        _b("MENU", "MENU", "menu", 0, 1), _b("EXIT", "EXIT", "exit", 1, 1))),
    Category("digital_sign", "Digital signs", "Power, source, play", "digital_sign.ir", (
        _b("POWER", "POWER", "power", 0, 0), _b("SOURCE", "INPUT", "input", 1, 0),
        _b("PLAY", "PLAY", "play", 0, 1), _b("STOP", "STOP", "stop", 1, 1))),
)


@lru_cache(maxsize=None)
def _index(file: str) -> dict[str, tuple[dict[str, str], ...]]:
    """Raw entries of one database grouped by button name (cheap: nothing encoded)."""
    out: dict[str, list[dict[str, str]]] = {}
    for entry in read_entries(_DIR / file):
        out.setdefault(entry["name"], []).append(entry)
    return {k: tuple(v) for k, v in out.items()}


def codes_for(category: Category, record: str) -> list[dict]:
    """Every distinct sendable code stored under ``record``, in database order."""
    seen: set[tuple[int, bytes]] = set()
    codes: list[dict] = []
    for entry in _index(category.file).get(record, ()):
        code = entry_to_code(entry)
        if code is None:
            continue
        key = (code["freq"], code["data"])
        if key not in seen:
            seen.add(key)
            codes.append(code)
    return codes


def code_count(category: Category, record: str) -> int:
    return len(_index(category.file).get(record, ()))


def get(category_id: str) -> Category | None:
    return next((c for c in CATEGORIES if c.id == category_id), None)
