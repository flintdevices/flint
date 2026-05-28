from __future__ import annotations
import re
from dataclasses import dataclass, field

_RE_HOST  = re.compile(r"^h\s+(\d+)\s+(\S+)")
_RE_PROBE = re.compile(r"^p\s+(\d+)\s+(\d+)")
_RE_DNS   = re.compile(r"^d\s+(\d+)\s+(\S+)")


@dataclass
class MtrHop:
    index: int
    host: str
    samples: list[float] = field(default_factory=list)

    @property
    def avg(self) -> float:
        return sum(self.samples) / len(self.samples) if self.samples else 0.0

    @property
    def jitter(self) -> float:
        if len(self.samples) < 2:
            return 0.0
        diffs = [abs(self.samples[i] - self.samples[i - 1]) for i in range(1, len(self.samples))]
        return sum(diffs) / len(diffs)

    @property
    def loss_pct(self) -> float:
        return 0.0


@dataclass
class MtrStats:
    target: str
    hops: list[MtrHop] = field(default_factory=list)


class MtrParser:
    def __init__(self, target: str) -> None:
        self.stats = MtrStats(target=target)

    def _hop(self, index: int) -> MtrHop | None:
        for h in self.stats.hops:
            if h.index == index:
                return h
        return None

    def feed(self, line: str) -> None:
        line = line.strip()

        m = _RE_HOST.match(line)
        if m:
            idx = int(m.group(1))
            host = m.group(2)
            if self._hop(idx) is None:
                self.stats.hops.append(MtrHop(index=idx, host=host))
            return

        m = _RE_PROBE.match(line)
        if m:
            idx = int(m.group(1))
            us = int(m.group(2))
            hop = self._hop(idx)
            if hop is not None:
                hop.samples.append(us / 1000.0)
            return

        m = _RE_DNS.match(line)
        if m:
            idx = int(m.group(1))
            hop = self._hop(idx)
            if hop is not None:
                hop.host = m.group(2)
