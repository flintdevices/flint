"""Read history (Momentum-style): every signal heard while listening, newest first.

Duplicates (same protocol + key, or for RAW the same pulse shape within ±20 %)
collapse into one row with a counter. Pure logic, no drawing, no hardware.
"""
from __future__ import annotations

from dataclasses import dataclass

from flint.core.i18n import tr
from tools.rf._visuals import durations_of

HISTORY_CAP = 50
_RAW_TOLERANCE = 0.20


@dataclass
class HistoryEntry:
    signal: dict
    count: int = 1
    last_seen: float = 0.0
    saved: bool = False


def same_signal(a: dict, b: dict) -> bool:
    pa, pb = a.get("protocol", "RAW"), b.get("protocol", "RAW")
    if pa != pb:
        return False
    if pa != "RAW":
        return a.get("key") == b.get("key") and a.get("bit_len") == b.get("bit_len")
    da, db = durations_of(a), durations_of(b)
    if not da or len(da) != len(db):
        return False
    return all(
        (x > 0) == (y > 0) and abs(abs(x) - abs(y)) <= _RAW_TOLERANCE * max(abs(x), abs(y))
        for x, y in zip(da, db)
    )


class SignalHistory:
    def __init__(self, cap: int = HISTORY_CAP) -> None:
        self.cap = cap
        self.entries: list[HistoryEntry] = []

    def __len__(self) -> int:
        return len(self.entries)

    def add(self, signal: dict, now: float) -> HistoryEntry:
        for i, e in enumerate(self.entries):
            if same_signal(e.signal, signal):
                e.count += 1
                e.last_seen = now
                self.entries.insert(0, self.entries.pop(i))
                return e
        entry = HistoryEntry(signal=signal, last_seen=now)
        self.entries.insert(0, entry)
        del self.entries[self.cap:]
        return entry

    def has_unsaved(self) -> bool:
        return any(not e.saved for e in self.entries)

    def clear(self) -> None:
        self.entries = []


def entry_label(e: HistoryEntry) -> str:
    sig = e.signal
    proto = str(sig.get("protocol", "RAW"))
    if proto == "RAW":
        return tr("RAW {n} pulses").format(n=len(durations_of(sig)))
    return f"{proto.split(' ')[0]} {int(sig.get('key') or 0):X}"


def entry_tag(e: HistoryEntry, now: float) -> str:
    age = max(0, int(now - e.last_seen))
    when = tr("{age}s").format(age=age) if age < 60 else tr("{age}m").format(age=age // 60)
    return tr("x{count} {when}").format(count=e.count, when=when) if e.count > 1 else when
