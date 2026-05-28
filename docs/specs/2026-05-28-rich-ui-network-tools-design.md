# Rich UI for Network Tools

**Date:** 2026-05-28  
**Status:** Approved  
**Scope:** mtr, airodump-ng, nmap, arp-scan + menu highlight system

---

## Context

The `ping` tool already has a rich UI: `StatCard` grid, `Sparkline`, `LineChart`, and `RichOutputScreen` with multi-page navigation. This spec extends the same pattern to four more tools and adds a shared `ScrollableTable` widget that two of them need.

Display constraints: 320×170 px, `_HEADER_H = 18`, `_FOOTER_H = 14`, `_CONTENT_H = 138`.

---

## 1. Shared Infrastructure

### 1.1 `ScrollableTable` widget

**File:** `flint/shell/widgets/scrollable_table.py`

```python
@dataclass
class ScrollableTable:
    columns: list[str]           # column header labels
    col_widths: list[int]        # column widths in px (must sum ≤ rect.w)
    rows: list[list[str]]        # live data — shared reference, mutated externally
    scroll_offset: int = 0
    highlight_last: bool = False # highlight the last row (used by MTR)

    def on_key(self, key: str) -> None: ...
    def render(self, draw, img, rect) -> None: ...
```

Rendering rules:
- Header row: labels in `TEXT_MUTED`, `TEXT_SIZE["xs"]`, background `STONE_800`
- Data rows: alternate `BG_ELEVATED` / `BG_SECONDARY`
- Last row highlighted when `highlight_last=True`: text in `CYAN_500`
- Scroll indicator: 2 px vertical bar on the right edge, proportional to scroll position, color `STONE_500`
- `on_key("UP")` / `on_key("DOWN")` adjust `scroll_offset`, clamped to valid range

Consumers: `MtrTool`, `ArpScanTool`.

---

## 2. Menu Highlight System

**File:** `flint/shell/menu_screen.py` (or wherever the tool list is rendered)

Tools with rich UI get two visual markers on the menu item:
- `★` prefix before the tool name
- Name rendered in `CYAN_500` instead of `TEXT_PRIMARY`

Tools that qualify: `ping`, `mtr`, `airodump_ng`, `nmap`, `arp_scan`.

Implementation: add a frozenset `RICH_UI_TOOL_IDS` in the menu rendering module. When rendering a menu row, check `tool.id in RICH_UI_TOOL_IDS` and apply the prefix + color.

---

## 3. MTR Rich UI

**Files:**
- `tools/net/mtr_parser.py` — new
- `tools/net/mtr.py` — replace stub with rich UI

### 3.1 Parser

MTR is invoked with `--raw` flag (appended by the tool, not exposed in params UI). Raw format emits one line per probe:

```
h <hop> <host>
p <hop> <latency_ms * 1000>
d <hop> <host_resolved>
```

`MtrStats` dataclass:
```python
@dataclass
class MtrHop:
    index: int
    host: str
    samples: list[float]   # latency in ms

    @property
    def loss_pct(self) -> float: ...
    @property
    def avg(self) -> float: ...
    @property
    def jitter(self) -> float: ...

@dataclass
class MtrStats:
    hops: list[MtrHop]
    target: str
```

`MtrParser.feed(line)` updates `MtrStats` in place.

### 3.2 Screens

**Page 1 — Hop table** (`RichOutputScreen` with `ScrollableTable`):

Columns: `HOP(24) | HOST(120) | LOSS(36) | AVG(40) | JITTER(40)` (total = 260 px, leaving 60 px for scroll indicator + padding).

`highlight_last=True` — the final hop (destination) is highlighted in `CYAN_500`.

UP/DOWN keys forwarded to `ScrollableTable.on_key()`.

**Page 2 — Sparkline of last hop** (`RichOutputScreen` with `Sparkline`):

Same layout as ping's chart page. `Sparkline` fed from `stats.hops[-1].samples` (live reference). Label shows target hostname.

**Page 3 — Raw text** (`OutputScreen`): full unfiltered output for debugging.

### 3.3 YAML change

`--raw` is appended programmatically in `_start_run` — not a user-visible param. No YAML change needed.

---

## 4. Airodump-ng Rich UI

**Files:**
- `tools/wifi/airodump_ng_parser.py` — new
- `tools/wifi/airodump_ng.py` — replace stub with rich UI

### 4.1 Invocation

The tool forces `--output-format csv` by appending it to argv in `_start_run` (not user-visible). This makes the output parseable line by line.

Airodump-ng CSV has two sections separated by a blank line:
1. AP section: `BSSID, First time seen, Last time seen, channel, Speed, Privacy, Cipher, Authentication, Power, # beacons, # IV, LAN IP, ID-length, ESSID, Key`
2. Client section: `Station MAC, First time seen, Last time seen, Power, # packets, BSSID, Probed ESSIDs`

`AirodumpParser.feed(line)` detects section by header row content and parses accordingly.

### 4.2 Data model

```python
@dataclass
class APEntry:
    bssid: str
    essid: str
    channel: int
    power: int      # dBm (negative)
    privacy: str    # WPA2, WPA, OPN, etc.
    beacons: int
    data: int       # # IV / data frames

@dataclass
class ClientEntry:
    mac: str
    bssid: str      # associated AP, "(not associated)" if probing
    power: int
    packets: int

@dataclass
class AirodumpStats:
    aps: list[APEntry]
    clients: list[ClientEntry]
```

### 4.3 Screens

**Page 1 — AP table** (`ScrollableTable`):

Columns: `CH(20) | ESSID(110) | PWR(36) | ENC(36) | DATA(36)` (total = 238 px).

Rows sorted by `power` descending (strongest signal first) — re-sorted on every update.

**Page 2 — Client table** (`ScrollableTable`):

Columns: `MAC(110) | BSSID(110) | PWR(36) | PKTS(36)` (total = 292 px).

**Page 3 — Raw text** (`OutputScreen`).

---

## 5. Nmap Rich UI

**Files:**
- `tools/net/nmap_parser.py` — new
- `tools/net/nmap.py` — replace stub with rich UI

### 5.1 Parser

Nmap text output (no extra flags required). Key patterns:

```
Nmap scan report for <host> (<ip>)
Host is up (0.0012s latency).
<port>/tcp   open   <service>
Nmap done: X IP addresses (Y hosts up) scanned in Z seconds
```

Also parse progress line:
```
Stats: X:XX elapsed; Y hosts completed (Z up), scanning ...
About XX.X% done; ETC: HH:MM (X:XX remaining)
```

```python
@dataclass
class PortEntry:
    port: int
    proto: str   # tcp/udp
    state: str   # open/closed/filtered
    service: str

@dataclass
class HostEntry:
    ip: str
    hostname: str
    latency: float | None
    ports: list[PortEntry]

@dataclass
class NmapStats:
    hosts: list[HostEntry]
    progress_pct: float | None   # 0.0–100.0, None until first progress line
    done: bool
    hosts_up: int
    elapsed: str
```

### 5.2 Screens

**Page 1 — Progress + live hosts** (`RichOutputScreen`, custom layout):

While scan is running: large progress percentage center-screen (`TEXT_SIZE["2xl"]`), elapsed time and ETC below in `TEXT_MUTED`. Host count badge (`X hosts up`) in top-right.

When `done=True`: page 1 auto-switches to show the host list (same as page 2).

**Page 2 — Host + port table** (`ScrollableTable`):

Columns: `HOST(140) | PORT(50) | SVC(80) | ST(30)` (total = 300 px).

Rows are flattened: for each `HostEntry`, one header row (IP/hostname, full width, `TEXT_ACCENT`) followed by one row per open port.

**Page 3 — Raw text** (`OutputScreen`).

---

## 6. Arp-scan Rich UI

**Files:**
- `tools/net/arp_scan_parser.py` — new
- `tools/net/arp_scan.py` — replace stub with rich UI

### 6.1 Parser

Arp-scan output format:
```
Interface: eth0, type: EN10MB, MAC: aa:bb:cc:dd:ee:ff, IPv4: 192.168.1.100
Starting arp-scan 1.10.0 with 256 hosts ...

192.168.1.1     aa:bb:cc:11:22:33       Vendor Name Here
192.168.1.5     dd:ee:ff:44:55:66       Another Vendor

4 packets received by filter, 0 packets dropped by kernel
Ending arp-scan 1.10.0: 256 hosts scanned in 2.145 seconds (119.35 hosts/sec). 2 responded
```

```python
@dataclass
class ArpEntry:
    ip: str
    mac: str
    vendor: str

@dataclass
class ArpStats:
    entries: list[ArpEntry]
    interface: str
    total_scanned: int
    elapsed: float | None
    done: bool
```

### 6.2 Screens

**Page 1 — Host table** (`ScrollableTable`):

Columns: `IP(90) | MAC(110) | VENDOR(100)` (total = 300 px).

Rows appear incrementally as hosts are discovered. Header shows `[N hosts]` counter updated live.

**Page 2 — Summary card** (`RichOutputScreen`, custom layout):

`StatCard` grid (2×2):
- `HOSTS` — count of `ArpEntry`
- `SCANNED` — `total_scanned`
- `IFACE` — `interface`
- `TIME` — elapsed seconds formatted as `Xs`

**Page 3 — Raw text** (`OutputScreen`).

---

## 7. Test Coverage

Each parser gets a unit test file (`tests/tools/net/test_*_parser.py`, `tests/tools/wifi/test_airodump_ng_parser.py`) with:
- Sample output fixtures (multi-line strings)
- Assertions on parsed fields after `feed()`
- Edge cases: empty output, partial lines, malformed lines

No hardware needed — parsers are pure functions of strings.

---

## 8. Implementation Order

1. `ScrollableTable` widget + tests
2. Menu highlight system
3. MTR (parser + UI) — most similar to ping, lowest risk
4. Arp-scan (parser + UI) — simplest parser
5. Airodump-ng (parser + UI) — CSV parsing
6. Nmap (parser + UI) — most complex (progress + flat host/port rows)

Each tool is independently shippable. Steps 3–6 can be done in any order after 1–2.
