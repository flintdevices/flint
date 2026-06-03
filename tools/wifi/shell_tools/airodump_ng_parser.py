from __future__ import annotations
import csv
import io
from dataclasses import dataclass, field


@dataclass
class APEntry:
    bssid: str
    essid: str
    channel: int
    power: int
    privacy: str
    beacons: int
    data: int


@dataclass
class ClientEntry:
    mac: str
    bssid: str
    power: int
    packets: int


@dataclass
class AirodumpStats:
    aps: list[APEntry] = field(default_factory=list)
    clients: list[ClientEntry] = field(default_factory=list)


class AirodumpParser:
    def __init__(self) -> None:
        self.stats = AirodumpStats()
        self._section: str = "none"

    def feed(self, line: str) -> None:
        stripped = line.strip()
        if not stripped:
            return

        if "Station MAC" in stripped and "First time seen" in stripped:
            self._section = "client"
            return

        if "BSSID" in stripped and "First time seen" in stripped and "ESSID" in stripped:
            self._section = "ap"
            return

        if self._section == "ap":
            self._parse_ap(stripped)
        elif self._section == "client":
            self._parse_client(stripped)

    def _parse_ap(self, line: str) -> None:
        try:
            reader = csv.reader(io.StringIO(line))
            fields = [f.strip() for f in next(reader)]
            if len(fields) < 15:
                return
            bssid = fields[0]
            channel = int(fields[3]) if fields[3].lstrip("-").isdigit() else 0
            privacy = fields[5]
            power = int(fields[8]) if fields[8].lstrip("-").isdigit() else 0
            beacons = int(fields[9]) if fields[9].isdigit() else 0
            data = int(fields[10]) if fields[10].isdigit() else 0
            essid = fields[13]
            for ap in self.stats.aps:
                if ap.bssid == bssid:
                    ap.channel = channel
                    ap.power = power
                    ap.privacy = privacy
                    ap.beacons = beacons
                    ap.data = data
                    ap.essid = essid
                    return
            self.stats.aps.append(
                APEntry(bssid=bssid, essid=essid, channel=channel,
                        power=power, privacy=privacy, beacons=beacons, data=data)
            )
        except (ValueError, StopIteration):
            pass

    def _parse_client(self, line: str) -> None:
        try:
            reader = csv.reader(io.StringIO(line))
            fields = [f.strip() for f in next(reader)]
            if len(fields) < 6:
                return
            mac = fields[0]
            power = int(fields[3]) if fields[3].lstrip("-").isdigit() else 0
            packets = int(fields[4]) if fields[4].isdigit() else 0
            bssid = fields[5]
            for c in self.stats.clients:
                if c.mac == mac:
                    c.power = power
                    c.packets = packets
                    c.bssid = bssid
                    return
            self.stats.clients.append(
                ClientEntry(mac=mac, bssid=bssid, power=power, packets=packets)
            )
        except (ValueError, StopIteration):
            pass
