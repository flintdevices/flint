from __future__ import annotations
import re
from dataclasses import dataclass, field


@dataclass
class PingStats:
    host: str
    sent: int = 0
    received: int = 0
    loss_pct: float = 0.0
    rtt_min: float = 0.0
    rtt_avg: float = 0.0
    rtt_max: float = 0.0
    jitter: float = 0.0
    samples: list[float] = field(default_factory=list)


_RE_PACKET = re.compile(r"time=(\d+\.?\d*)\s*ms")
_RE_RTT    = re.compile(r"rtt min/avg/max/mdev\s*=\s*([\d.]+)/([\d.]+)/([\d.]+)/([\d.]+)")
_RE_LOSS   = re.compile(r"(\d+) packets transmitted,\s*(\d+) received,\s*([\d.]+)%")


class PingParser:
    def __init__(self, host: str) -> None:
        self.stats = PingStats(host=host)

    def feed(self, line: str) -> None:
        m = _RE_PACKET.search(line)
        if m:
            self.stats.samples.append(float(m.group(1)))
            return

        m = _RE_RTT.search(line)
        if m:
            self.stats.rtt_min = float(m.group(1))
            self.stats.rtt_avg = float(m.group(2))
            self.stats.rtt_max = float(m.group(3))
            self.stats.jitter  = float(m.group(4))
            return

        m = _RE_LOSS.search(line)
        if m:
            self.stats.sent     = int(m.group(1))
            self.stats.received = int(m.group(2))
            self.stats.loss_pct = float(m.group(3))
