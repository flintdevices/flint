"""MIFARE Classic dictionary attack orchestration (issue #224): tries each
key in a dictionary against each sector of a card, authenticating and
reading every block of sectors it can open. Pure orchestration (HAL calls
only, via ctx.hal) -- no drawing. Mirrors tools/ir/_library.py and
tools/nfc/_library.py's split of pure logic from the tool/UI layer.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

from flint.hal import _mifare_classic

_KEY_TYPES = ("A", "B")


@dataclass
class SectorResult:
    sector: int
    key_type: "str | None" = None
    key: "bytes | None" = None
    blocks: "dict[int, bytes]" = field(default_factory=dict)

    @property
    def cracked(self) -> bool:
        return self.key is not None


@dataclass
class AttackResult:
    block_count: int
    sectors: "dict[int, SectorResult]" = field(default_factory=dict)
    truncated: bool = False

    @property
    def sectors_found(self) -> int:
        return sum(1 for s in self.sectors.values() if s.cracked)

    @property
    def sectors_total(self) -> int:
        return _mifare_classic.sector_count(self.block_count)


def run_dictionary_attack(
    hal, block_count: int, keys: "list[bytes]", timeout_s: float = 60.0,
    on_progress: "Callable[[int, int], None] | None" = None,
    stop: "Callable[[], bool] | None" = None,
) -> AttackResult:
    """Tries every key in `keys` (key A then key B) against every sector
    of a `block_count`-block card, stopping a sector's search as soon as
    a key works, then reads every block of that sector. The discovered
    key is substituted into the trailer block's key field flint just
    proved it (a real card never discloses either key on read -- see
    RealNfcHAL.nfc_mifare_classic_auth()).

    Bounded by `timeout_s` wall-clock, not a per-key budget: real
    on-device dictionary-attack throughput is unmeasured (issue #224), so
    a fixed per-key timeout would be a guess. `result.truncated` is True
    if the deadline (or `stop()`) cut the attack short -- the caller gets
    back whatever sectors were already cracked, same spirit as RF's
    rf_record() truncation.
    """
    deadline = time.monotonic() + timeout_s
    result = AttackResult(block_count=block_count)
    sector_count = _mifare_classic.sector_count(block_count)
    for sector in range(sector_count):
        if (stop and stop()) or time.monotonic() >= deadline:
            result.truncated = True
            break
        if on_progress:
            on_progress(sector, sector_count)
        result.sectors[sector] = _attack_sector(hal, sector, block_count, keys, deadline, stop)
    _close_quietly(hal)
    return result


def _close_quietly(hal) -> None:
    """Real hardware can glitch mid-session (a transient SPI/field hiccup --
    see docs/superpowers/specs/2026-11-30-mifare-classic-hw-findings.md);
    closing the session is cleanup, not something that should turn into an
    uncaught exception that kills the whole attack after real work was
    already done."""
    try:
        hal.nfc_mifare_classic_close()
    except Exception:
        pass


def _attack_sector(
    hal, sector: int, block_count: int, keys: "list[bytes]",
    deadline: float, stop: "Callable[[], bool] | None",
) -> SectorResult:
    sr = SectorResult(sector=sector)
    trailer = _mifare_classic.sector_trailer_block(sector, block_count)
    for key in keys:
        if (stop and stop()) or time.monotonic() >= deadline:
            break
        found_type = _try_auth(hal, trailer, key)
        if found_type is None:
            continue
        sr.key_type, sr.key = found_type, key
        first = _mifare_classic.sector_first_block(sector, block_count)
        for block in range(first, trailer + 1):
            try:
                data = hal.nfc_mifare_classic_read_block(block)
            except Exception:
                # A mid-sector HAL hiccup loses that one block, not the
                # sector's already-proven key or the rest of the attack.
                data = None
            if data is not None:
                sr.blocks[block] = data
        _reveal_trailer_key(sr, trailer, found_type, key)
        _close_quietly(hal)
        break
    return sr


def _try_auth(hal, trailer: int, key: bytes) -> "str | None":
    """One key against both key types. A real-hardware hiccup on a single
    attempt (confirmed intermittent even for a key known to work -- see the
    findings doc) must not abort the whole dictionary attack; it is
    indistinguishable here from the key simply being wrong, which is the
    expected, common outcome anyway."""
    for key_type in _KEY_TYPES:
        try:
            if hal.nfc_mifare_classic_auth(trailer, key, key_type):
                return key_type
        except Exception:
            continue
    return None


def _reveal_trailer_key(sr: SectorResult, trailer: int, key_type: str, key: bytes) -> None:
    data = sr.blocks.get(trailer)
    if data is None:
        return
    out = bytearray(data)
    if key_type == "A":
        out[0:6] = key
    else:
        out[10:16] = key
    sr.blocks[trailer] = bytes(out)
