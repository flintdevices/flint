from __future__ import annotations
import re
from dataclasses import dataclass, field

_RE_IFACE  = re.compile(r"^Interface:\s+(\S+),")
_RE_HOST   = re.compile(r"^(\d+\.\d+\.\d+\.\d+)\s+([0-9a-f:]{17})\s+(.+)$", re.IGNORECASE)
_RE_ENDING = re.compile(r"^Ending arp-scan.*?:\s+(\d+) hosts scanned in ([\d.]+) seconds")


@dataclass
class ArpEntry:
    ip: str
    mac: str
    vendor: str


@dataclass
class ArpStats:
    entries: list[ArpEntry] = field(default_factory=list)
    interface: str = ""
    total_scanned: int = 0
    elapsed: float | None = None
    done: bool = False


class ArpScanParser:
    def __init__(self) -> None:
        self.stats = ArpStats()

    def feed(self, line: str) -> None:
        line = line.strip()

        m = _RE_IFACE.match(line)
        if m:
            self.stats.interface = m.group(1)
            return

        m = _RE_HOST.match(line)
        if m:
            self.stats.entries.append(
                ArpEntry(ip=m.group(1), mac=m.group(2), vendor=m.group(3).strip())
            )
            return

        m = _RE_ENDING.match(line)
        if m:
            self.stats.total_scanned = int(m.group(1))
            self.stats.elapsed = float(m.group(2))
            self.stats.done = True
