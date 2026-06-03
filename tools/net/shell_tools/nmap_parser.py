from __future__ import annotations
import re
from dataclasses import dataclass, field

_RE_REPORT   = re.compile(r"^Nmap scan report for (?:(\S+)\s+\((\d+\.\d+\.\d+\.\d+)\)|(\d+\.\d+\.\d+\.\d+))")
_RE_HOST_UP  = re.compile(r"Host is up \(([\d.]+)s latency\)")
_RE_PORT     = re.compile(r"^(\d+)/(tcp|udp)\s+(\S+)\s+(\S+)")
_RE_DONE     = re.compile(r"Nmap done:.*\((\d+) host.*up\).*in ([\d.]+) seconds")
_RE_PROGRESS = re.compile(r"About ([\d.]+)% done")


@dataclass
class PortEntry:
    port: int
    proto: str
    state: str
    service: str


@dataclass
class HostEntry:
    ip: str
    hostname: str
    latency: float | None = None
    ports: list[PortEntry] = field(default_factory=list)


@dataclass
class NmapStats:
    hosts: list[HostEntry] = field(default_factory=list)
    progress_pct: float | None = None
    done: bool = False
    hosts_up: int = 0
    elapsed: str = ""


class NmapParser:
    def __init__(self) -> None:
        self.stats = NmapStats()
        self._current: HostEntry | None = None

    def feed(self, line: str) -> None:
        line = line.strip()

        m = _RE_REPORT.match(line)
        if m:
            if m.group(1):
                hostname, ip = m.group(1), m.group(2)
            else:
                ip = m.group(3)
                hostname = ip
            self._current = HostEntry(ip=ip, hostname=hostname)
            self.stats.hosts.append(self._current)
            return

        if self._current is not None:
            m = _RE_HOST_UP.search(line)
            if m:
                self._current.latency = float(m.group(1))
                return

            m = _RE_PORT.match(line)
            if m:
                self._current.ports.append(PortEntry(
                    port=int(m.group(1)),
                    proto=m.group(2),
                    state=m.group(3),
                    service=m.group(4),
                ))
                return

        m = _RE_DONE.search(line)
        if m:
            self.stats.hosts_up = int(m.group(1))
            self.stats.elapsed = m.group(2)
            self.stats.done = True
            return

        m = _RE_PROGRESS.search(line)
        if m:
            self.stats.progress_pct = float(m.group(1))
