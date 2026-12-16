"""Flipper ``.sub`` files: parse and write (no drawing, no hardware).

Two file types are supported, both ``Version: 1``:

* ``Flipper SubGhz RAW File``: ``RAW_Data`` lines of signed microsecond durations
  (positive = carrier on, negative = off), the same format as flint's signal["data"].
* ``Flipper SubGhz Key File``: ``Protocol`` / ``Bit`` / ``Key`` / ``TE``.

Unknown fields are kept in order and written back, so Momentum extras such as
GPS coordinates survive a round trip.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from flint.core.i18n import tr
from tools.rf import protocols

RAW_FILETYPE = "Flipper SubGhz RAW File"
KEY_FILETYPE = "Flipper SubGhz Key File"
DEFAULT_PRESET = "FuriHalSubGhzPresetOok650Async"
RAW_VALUES_PER_LINE = 512
_KNOWN = {"Filetype", "Version", "Frequency", "Preset", "Protocol", "RAW_Data", "Bit", "Key", "TE"}
_PRESET_PREFIX = "FuriHalSubGhzPreset"


class SubFileError(Exception):
    """A .sub file flint cannot read. The message is fit for the user."""


@dataclass
class SubFile:
    frequency: int                                   # Hz
    preset: str = DEFAULT_PRESET
    protocol: str = "RAW"
    raw: list[int] = field(default_factory=list)     # RAW files only
    bits: int | None = None                          # Key files only
    key: int | None = None
    te: int | None = None
    extra: list[tuple[str, str]] = field(default_factory=list)

    @property
    def is_raw(self) -> bool:
        return self.protocol == "RAW"

    @property
    def freq_mhz(self) -> float:
        return self.frequency / 1_000_000


def parse(text: str) -> SubFile:
    fields: list[tuple[str, str]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, _, val = line.partition(":")
        fields.append((key.strip(), val.strip()))
    scalars = {k: v for k, v in fields if k != "RAW_Data"}
    filetype = scalars.get("Filetype", "")
    if filetype not in (RAW_FILETYPE, KEY_FILETYPE):
        raise SubFileError(
            tr("Not a Sub-GHz file ({filetype}).").format(filetype=filetype or tr("no Filetype"))
        )
    try:
        frequency = int(scalars["Frequency"])
    except (KeyError, ValueError):
        raise SubFileError(tr("Missing or bad Frequency.")) from None
    sub = SubFile(frequency=frequency, preset=scalars.get("Preset", DEFAULT_PRESET),
                  protocol=scalars.get("Protocol", "RAW"))
    if sub.is_raw:
        try:
            sub.raw = [int(x) for k, v in fields if k == "RAW_Data" for x in v.split()]
        except ValueError:
            raise SubFileError(tr("Bad RAW_Data values.")) from None
        if not sub.raw:
            raise SubFileError(tr("RAW file has no RAW_Data."))
    else:
        try:
            sub.bits = int(scalars["Bit"])
            sub.key = int(scalars["Key"].replace(" ", ""), 16)
            sub.te = int(scalars["TE"]) if "TE" in scalars else None
        except (KeyError, ValueError):
            raise SubFileError(tr("Bad {protocol} key data.").format(protocol=sub.protocol)) from None
    sub.extra = [(k, v) for k, v in fields if k not in _KNOWN]
    return sub


def dumps(sub: SubFile) -> str:
    lines = [
        f"Filetype: {RAW_FILETYPE if sub.is_raw else KEY_FILETYPE}",
        "Version: 1",
        f"Frequency: {sub.frequency}",
        f"Preset: {sub.preset}",
    ]
    lines += [f"{k}: {v}" for k, v in sub.extra if k.startswith("Custom_preset")]
    lines.append(f"Protocol: {sub.protocol}")
    if sub.is_raw:
        for i in range(0, len(sub.raw), RAW_VALUES_PER_LINE):
            chunk = sub.raw[i:i + RAW_VALUES_PER_LINE]
            lines.append("RAW_Data: " + " ".join(str(d) for d in chunk))
    else:
        lines.append(f"Bit: {sub.bits}")
        key_bytes = (sub.key or 0).to_bytes(8, "big")
        lines.append("Key: " + " ".join(f"{b:02X}" for b in key_bytes))
        if sub.te is not None:
            lines.append(f"TE: {sub.te}")
    lines += [f"{k}: {v}" for k, v in sub.extra if not k.startswith("Custom_preset")]
    return "\n".join(lines) + "\n"


def load(path: Path) -> SubFile:
    try:
        text = path.read_text(errors="replace")
    except OSError as exc:
        raise SubFileError(tr("Can't read file: {error}").format(error=exc.strerror or exc)) from None
    return parse(text)


def save(path: Path, sub: SubFile) -> None:
    """Write atomically (tmp file + replace)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(dumps(sub))
    tmp.replace(path)


def from_signal(signal: dict) -> SubFile:
    """A HAL signal dict (after try_decode) as a SubFile: a recognized,
    encodable protocol becomes a Key file, else RAW."""
    freq = int(signal.get("freq_hz") or 433_920_000)
    preset = str(signal.get("preset") or "")
    if not preset.startswith(_PRESET_PREFIX):
        preset = DEFAULT_PRESET
    protocol = protocols.canonical_name(str(signal.get("protocol", "")))
    key = signal.get("key")
    if protocol and protocol != "RAW" and key is not None:
        bits = int(signal.get("bit_len") or 0)
        te = int(signal.get("te") or 0) or None
        if protocols.encode(protocol, int(key), bits, te) is not None:
            return SubFile(frequency=freq, preset=preset, protocol=protocol,
                           bits=bits, key=int(key), te=te)
    try:
        raw = [int(x) for x in str(signal.get("data", "")).split()]
    except ValueError:
        raw = []
    return SubFile(frequency=freq, preset=preset, protocol="RAW", raw=raw)
