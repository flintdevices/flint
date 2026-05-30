# Flint Feature Roadmap — ESP32Marauder · Bruce · Raspyjack

This document is the **source of truth** for porting features from the three reference projects to Flint.
It serves as a basis for: creating tools (`tools/`), expanding the HAL (`flint/hal/`), opening GitHub issues, writing contribution skills, and guiding developers.

---

## How to use this document

| Goal | What to read |
|------|-------------|
| Open GitHub issues | **Description**, **Origin → files**, **Suggested label** columns |
| Implement a tool | **Flint: where to fit**, **Implementation**, **Dependencies** columns |
| Write a porting skill | **Implementation** + **Technical notes** columns |
| Guide a contributor | Full row — all columns |

---

## Legend

| Field | Values |
|-------|--------|
| **Origin** | `[M]` ESP32Marauder · `[B]` Bruce · `[R]` Raspyjack |
| **Status** | `🔲 Planned` · `🔄 In progress` · `✅ Implemented` · `⚠️ Partial` · `❌ Out of scope` |
| **Complexity** | `🟢 Low` · `🟡 Medium` · `🔴 High` |
| **Flint: layer** | `tool` = new file in `tools/` · `hal` = new method in `flint/hal/base.py` · `shell` = shell/UI · `both` = tool + HAL |

---

## 1. WiFi — Scanning and Reconnaissance

### 1.1 Access Point Scan

| Field | Value |
|-------|-------|
| **Status** | ✅ Implemented |
| **Origin** | [M][B][R] |
| **Description** | Scans all 2.4GHz (and 5GHz when supported) channels listing SSID, BSSID, channel, RSSI and security. Foundation for almost all WiFi attacks. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `scanall()` |
| **Refs — Bruce** | `src/modules/wifi/wifiscan.cpp` |
| **Refs — Raspyjack** | `payloads/reconnaissance/wifi_survey.py` |
| **Flint: where to fit** | `tools/wifi/wifi_scan.py` (already exists), `flint/hal/base.py` → `wifi_scan()` (already exists) |
| **Flint: layer** | ✅ already implemented |
| **Technical notes** | HAL mock in `flint/hal/mock/wifi.py`. Real in `flint/hal/real/wifi.py`. Requires interface in managed mode. |
| **GitHub label** | — (already implemented) |
| **GitHub issue** | — |

---

### 1.2 Station/Associated Client Scan

| Field | Value |
|-------|-------|
| **Status** | ✅ Implemented |
| **Origin** | [M][B][R] |
| **Description** | Lists client devices associated with nearby APs — MAC, parent AP, last signal seen, vendor OUI. Useful as a prerequisite for targeted deauth. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sniffBeacon()`, `Station` struct |
| **Refs — Bruce** | `src/modules/wifi/stations.cpp` |
| **Refs — Raspyjack** | `payloads/reconnaissance/client_hackstats.py` |
| **Flint: where to fit** | `tools/wifi/station_scan.py` · HAL: `wifi_station_scan() -> list[dict]` |
| **Flint: layer** | both |
| **Complexity** | 🟡 Medium — requires monitor mode + 802.11 frame parser |
| **Dependencies** | `airmon-ng`, `airodump-ng` (already has YAML) or `scapy` |
| **Technical notes** | Needs interface in monitor mode. Use `airodump-ng` as ShellTool or Scapy in worker thread. OUI lookup via local file (e.g. `manuf`). |
| **GitHub label** | `feature`, `wifi`, `recon` |
| **GitHub issue** | — |

---

### 1.3 Real-time Signal Monitor (RSSI)

| Field | Value |
|-------|-------|
| **Status** | ✅ Implemented |
| **Origin** | [M][B] |
| **Description** | Displays signal strength (RSSI) graph of a target AP over time — useful for physical device triangulation. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sigmon()` |
| **Refs — Bruce** | `src/modules/wifi/sigmon.cpp` |
| **Flint: where to fit** | `tools/wifi/sigmon.py` · uses `widgets/line_chart.py` (already exists) |
| **Flint: layer** | tool |
| **Complexity** | 🟢 Low — LineChart widget already ready |
| **Dependencies** | `wifi_scan` HAL, `flint/shell/widgets/line_chart.py` |
| **Technical notes** | Poll every 1s in worker thread. Render with `LineChart` widget. Target BSSID selected via parameter. |
| **GitHub label** | `feature`, `wifi`, `ui` |
| **GitHub issue** | — |

---

### 1.4 Probe Request Capture

| Field | Value |
|-------|-------|
| **Status** | ✅ Implemented |
| **Origin** | [M][B][R] |
| **Description** | Captures Probe Request frames emitted by nearby devices searching for known networks. Reveals history of visited networks. Foundation for Karma Attack. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sniffProbe()` |
| **Refs — Bruce** | `src/modules/wifi/probescan.cpp` |
| **Refs — Raspyjack** | `payloads/reconnaissance/wifi_probe_dump.py` |
| **Flint: where to fit** | `tools/wifi/probe_scan.py` · HAL: `wifi_sniff_probes(iface, callback)` |
| **Flint: layer** | both |
| **Complexity** | 🟡 Medium |
| **Dependencies** | Monitor mode, `scapy` or `airodump-ng` |
| **Technical notes** | Uses Scapy `sniff(iface, prn, filter="type mgt subtype probe-req")` in thread. Saves SSID + source MAC. |
| **GitHub label** | `feature`, `wifi`, `recon` |
| **GitHub issue** | — |

---

### 1.5 Beacon Frame Capture

| Field | Value |
|-------|-------|
| **Status** | ✅ Implemented |
| **Origin** | [M][B] |
| **Description** | Captures and logs all 802.11 beacons — useful for passive inventory without sending any frames. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sniffBeacon()` |
| **Refs — Bruce** | `src/modules/wifi/sniffbeacon.cpp` |
| **Flint: where to fit** | `tools/wifi/beacon_monitor.py` |
| **Flint: layer** | tool |
| **Complexity** | 🟢 Low |
| **Dependencies** | Monitor mode, `scapy` |
| **GitHub label** | `feature`, `wifi`, `recon` |
| **GitHub issue** | — |

---

### 1.6 PMKID Capture (WPA/WPA2)

| Field | Value |
|-------|-------|
| **Status** | ✅ Implemented |
| **Origin** | [M][B][R] |
| **Description** | Extracts PMKID from the first EAPOL frame without needing to capture the full handshake. Allows offline cracking (hashcat mode 22000). |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sniffPMKID()` |
| **Refs — Bruce** | `src/modules/wifi/pmkid.cpp` |
| **Refs — Raspyjack** | `payloads/wifi/pmkid_grab.py` |
| **Flint: where to fit** | `tools/wifi/pmkid_capture.py` · uses `hcxdumptool` as ShellTool |
| **Flint: layer** | tool (ShellTool) |
| **Complexity** | 🟡 Medium |
| **Dependencies** | `hcxdumptool`, `hcxtools`, monitor mode |
| **Technical notes** | Output `.pcapng` → convert with `hcxpcapngtool` → hashcat 22000. Save via `storage_set`. |
| **GitHub label** | `feature`, `wifi`, `attack` |
| **GitHub issue** | — |

---

### 1.7 WPA Handshake Capture

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [B][R] |
| **Description** | Captures the WPA2 4-way handshake (with or without forced deauth) for offline cracking. |
| **Refs — Bruce** | `src/modules/wifi/handshake.cpp` → `captureHandshake()` |
| **Refs — Raspyjack** | `payloads/wifi/handshake_hunter.py`, `payloads/wifi/wifi_handshake_auto.py` |
| **Flint: where to fit** | `tools/wifi/handshake_capture.py` · uses `airodump-ng` + `aireplay-ng` |
| **Flint: layer** | tool (composite ShellTool) |
| **Complexity** | 🟡 Medium |
| **Dependencies** | `aircrack-ng` suite, monitor mode |
| **Technical notes** | Coordinates `airodump-ng` (capture) + `aireplay-ng -0` (optional deauth). Detect handshake in `.cap`. Save to `loot/`. |
| **GitHub label** | `feature`, `wifi`, `attack` |
| **GitHub issue** | — |

---

### 1.8 Wardriving (WiFi + GPS)

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [M][B][R] |
| **Description** | Continuously scans WiFi networks while recording GPS coordinates. Generates a Wigle-compatible file for mapping. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `wardrive()`, `esp32_marauder/GpsInterface.cpp` |
| **Refs — Bruce** | `src/modules/gps/wardriving.cpp` |
| **Refs — Raspyjack** | `payloads/reconnaissance/WigleStats.py`, `payloads/hardware/gps_live.py` |
| **Flint: where to fit** | `tools/wifi/wardriving.py` · HAL: `gps_read() -> dict` |
| **Flint: layer** | both (new HAL + tool) |
| **Complexity** | 🔴 High — GPS + parallel WiFi scan + CSV output |
| **Dependencies** | `gpsd` or serial GPS access, `kismet` (optional) |
| **Technical notes** | GPS via `gpsd-py3` or serial NMEA reading in separate thread. Wigle CSV output: `WigleWifi-1.4` header. |
| **GitHub label** | `feature`, `wifi`, `gps`, `recon` |
| **GitHub issue** | — |

---

### 1.9 Host Network Port Scan

| Field | Value |
|-------|-------|
| **Status** | ⚠️ Partial |
| **Origin** | [M][B][R] |
| **Description** | Discovers active hosts and open ports (SSH, HTTP, HTTPS, RDP, Telnet, etc) on the local network. |
| **Refs — Marauder** | `esp32_marauder/CommandLine.cpp` → `portscan` |
| **Refs — Bruce** | `src/modules/wifi/scan_hosts.cpp` |
| **Refs — Raspyjack** | `payloads/reconnaissance/autoNmapScan.py`, `nmap_parser.py` |
| **Flint: where to fit** | `tools/net/nmap.py` (YAML already exists), enhance with rich output |
| **Flint: layer** | tool |
| **Complexity** | 🟢 Low — ShellTool already structured |
| **Dependencies** | `nmap` |
| **Technical notes** | The `tools/net/nmap.yaml` YAML already exists. Missing rich output screen with hosts/ports table. |
| **GitHub label** | `enhancement`, `net`, `recon` |
| **GitHub issue** | — |

---

### 1.10 MAC Tracking (device tracking)

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [M] |
| **Description** | Monitors the presence/absence of a specific MAC in the area, logging timestamps. Useful for surveillance and physical intrusion detection. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `mactrack()` |
| **Flint: where to fit** | `tools/wifi/mac_tracker.py` |
| **Flint: layer** | tool |
| **Complexity** | 🟢 Low |
| **Dependencies** | Monitor mode, `scapy` |
| **GitHub label** | `feature`, `wifi`, `recon` |
| **GitHub issue** | — |

---

### 1.11 Evil Twin / Pineapple Detection

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [M][R] |
| **Description** | Detects APs cloning known SSIDs with a different BSSID (Evil Twin) and WiFi Pineapple-type equipment in the area. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sniffPineScan()` |
| **Refs — Raspyjack** | `payloads/wifi/evil_twin.py` (passive detection) |
| **Flint: where to fit** | `tools/wifi/evil_twin_detect.py` |
| **Flint: layer** | tool |
| **Complexity** | 🟡 Medium |
| **Dependencies** | Monitor mode, beacon scan |
| **GitHub label** | `feature`, `wifi`, `defense` |
| **GitHub issue** | — |

---

## 2. WiFi — Attacks

### 2.1 Deauth (generic and targeted)

| Field | Value |
|-------|-------|
| **Status** | ✅ Implemented |
| **Origin** | [M][B][R] |
| **Description** | Sends 802.11 deauthentication frames to disconnect clients from an AP. Generic mode (broadcast) or targeted (specific MAC). |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `deauth()` |
| **Refs — Bruce** | `src/modules/wifi/deauth.cpp` |
| **Refs — Raspyjack** | `payloads/wifi/deauth.py` |
| **Flint: where to fit** | `tools/wifi/wifi_deauth.py` (already exists, check completeness) · uses `aireplay-ng -0` |
| **Flint: layer** | tool (ShellTool) |
| **Complexity** | 🟢 Low |
| **Dependencies** | `aireplay-ng`, monitor mode + injection |
| **Technical notes** | `aireplay-ng -0 <count> -a <BSSID> [-c <client>] <iface>`. Count=0 = continuous. Warn user about legality. |
| **GitHub label** | `enhancement`, `wifi`, `attack` |
| **GitHub issue** | — |

---

### 2.2 Beacon Spam

| Field | Value |
|-------|-------|
| **Status** | ✅ Implemented |
| **Origin** | [M][B][R] |
| **Description** | Broadcasts hundreds of fake beacons creating ghost WiFi networks visible in scanners. Variants: custom list, funny SSIDs, rickroll. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `beacon()`, `funnyBeacon()` · SSID list in `esp32_marauder/settings.h` |
| **Refs — Bruce** | `src/modules/wifi/beaconspam.cpp` |
| **Refs — Raspyjack** | `payloads/wifi/beacon_flood.py` |
| **Flint: where to fit** | `tools/wifi/beacon_spam.py` · uses `scapy` or `mdk4` |
| **Flint: layer** | tool |
| **Complexity** | 🟡 Medium |
| **Dependencies** | `mdk4` (preferred) or `scapy`, 802.11 injection |
| **Technical notes** | `mdk4 <iface> b -f <ssid_list_file>`. Include funny SSID list as preset. Parameters: SSID list, speed (pps), channel. |
| **GitHub label** | `feature`, `wifi`, `attack` |
| **GitHub issue** | — |

---

### 2.3 Karma Attack

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [M][B][R] |
| **Description** | Responds to any Probe Request with a matching beacon, causing the device to automatically connect to the rogue AP. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `karma()` |
| **Refs — Bruce** | `src/modules/wifi/karma.cpp` |
| **Refs — Raspyjack** | `payloads/wifi/karma_ap.py` |
| **Flint: where to fit** | `tools/wifi/karma.py` · uses `hostapd-wpe` or `bettercap` caplet |
| **Flint: layer** | tool (ShellTool) |
| **Complexity** | 🔴 High — requires simultaneous AP mode + probe listener |
| **Dependencies** | `hostapd` or `bettercap`, AP mode + monitor |
| **GitHub label** | `feature`, `wifi`, `attack` |
| **GitHub issue** | — |

---

### 2.4 Evil Twin + Deauth

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [B][R] |
| **Description** | Clones a real AP (same SSID and spoofed BSSID), deauths the legitimate AP and captures client connections on the rogue AP. |
| **Refs — Bruce** | `src/modules/wifi/eviltwin.cpp` → `deauthAndClone()` |
| **Refs — Raspyjack** | `payloads/wifi/evil_twin.py` |
| **Flint: where to fit** | `tools/wifi/evil_twin.py` · orchestrates `hostapd` + `aireplay-ng` + `dnsmasq` |
| **Flint: layer** | tool |
| **Complexity** | 🔴 High — multiple processes, two interfaces |
| **Dependencies** | `hostapd`, `dnsmasq`, `aireplay-ng`, 2x WiFi interfaces |
| **Technical notes** | Orchestrate: (1) iface1 monitor → continuous deauth; (2) iface2 AP → hostapd with cloned SSID; (3) dnsmasq DHCP. |
| **GitHub label** | `feature`, `wifi`, `attack` |
| **GitHub issue** | — |

---

### 2.5 WPA Cracking (local)

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [B][R] |
| **Description** | Runs a dictionary/brute-force attack on a `.cap` handshake or PMKID hash. |
| **Refs — Raspyjack** | `payloads/wifi/wpa_cracker.py` |
| **Refs — Bruce** | `src/modules/wifi/wpacrack.cpp` |
| **Flint: where to fit** | `tools/wifi/wpa_crack.py` · uses `aircrack-ng` or `hashcat` |
| **Flint: layer** | tool (ShellTool) |
| **Complexity** | 🟡 Medium |
| **Dependencies** | `aircrack-ng` or `hashcat`, wordlist |
| **Technical notes** | Input: `.cap` file (from `handshake_capture`) + wordlist. Output: password or "not found". Integrate with loot browser. |
| **GitHub label** | `feature`, `wifi`, `attack` |
| **GitHub issue** | — |

---

### 2.6 WPS Pixie Dust

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [R] |
| **Description** | Exploits a vulnerability in the WPS protocol to recover the AP password without full brute-force. |
| **Refs — Raspyjack** | `payloads/wifi/wps_pixie.py` |
| **Flint: where to fit** | `tools/wifi/wps_attack.py` · uses `reaver` or `bully` |
| **Flint: layer** | tool (ShellTool) |
| **Complexity** | 🟡 Medium |
| **Dependencies** | `reaver` or `bully`, monitor mode |
| **GitHub label** | `feature`, `wifi`, `attack` |
| **GitHub issue** | — |

---

### 2.7 SAE Commit Flood (WPA3 DoS)

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [M] |
| **Description** | Floods the AP with forged SAE Commit frames, causing DoS on WPA3 networks. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sae()` |
| **Flint: where to fit** | `tools/wifi/wpa3_dos.py` · uses `scapy` to forge frames |
| **Flint: layer** | tool |
| **Complexity** | 🔴 High — requires knowledge of SAE frames |
| **Dependencies** | `scapy >= 2.5`, 802.11 injection |
| **GitHub label** | `feature`, `wifi`, `attack` |
| **GitHub issue** | — |

---

## 3. Evil Portal / Captive Portal

### 3.1 Evil Portal with credential capture

| Field | Value |
|-------|-------|
| **Status** | ✅ Implemented |
| **Origin** | [M][B][R] |
| **Description** | Starts a rogue AP with a captive portal that mimics login pages (ISPs, hotels, corporate networks). Captures submitted user/password. |
| **Refs — Marauder** | `esp32_marauder/EvilPortal.cpp`, templates on SD |
| **Refs — Bruce** | `src/modules/wifi/evil_portal/` · `sd_files/portals/` (HTML templates) |
| **Refs — Raspyjack** | `payloads/wifi/captive_portal.py` · `DNSSpoof/sites/` (86+ templates) · `payloads/wifi/evil_portal/` (84+ templates) |
| **Flint: where to fit** | `tools/wifi/evil_portal.py` · uses `hostapd` + `dnsmasq` + embedded Python HTTP server |
| **Flint: layer** | tool |
| **Complexity** | 🔴 High |
| **Dependencies** | `hostapd`, `dnsmasq`, `iptables`, HTML templates |
| **Technical notes** | Flow: (1) AP with `hostapd`; (2) DHCP + wildcard DNS with `dnsmasq`; (3) `iptables` redirects everything to port 80; (4) HTTP server serves template; (5) credential POST saved to `loot/`. Parameters: SSID, template, with/without deauth. |
| **GitHub label** | `feature`, `wifi`, `attack` |
| **GitHub issue** | — |

---

### 3.2 DNS Spoof (multi-site)

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [R] |
| **Description** | Redirects DNS queries for specific domains to controlled IPs. 86+ fake site templates included. |
| **Refs — Raspyjack** | `DNSSpoof/` · `DNSSpoof/sites/` (HTML templates for Google, Facebook, Netflix…) |
| **Flint: where to fit** | `tools/net/dns_spoof.py` · uses `bettercap` caplet or `dnsspoof` |
| **Flint: layer** | tool (ShellTool) |
| **Complexity** | 🟡 Medium |
| **Dependencies** | `bettercap` or `dnsspoof`, prior MITM position |
| **GitHub label** | `feature`, `net`, `attack` |
| **GitHub issue** | — |

---

## 4. Network — MITM and Network Attacks

### 4.1 ARP MITM

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [B][R] |
| **Description** | Poisons ARP tables of two hosts (gateway + victim) to intercept and relay traffic (classic man-in-the-middle). |
| **Refs — Bruce** | `src/modules/network/netcut.cpp` |
| **Refs — Raspyjack** | `payloads/network/arp_mitm.py` |
| **Flint: where to fit** | `tools/net/arp_mitm.py` · uses `arpspoof` or `bettercap` |
| **Flint: layer** | tool (ShellTool) |
| **Complexity** | 🟡 Medium |
| **Dependencies** | `arpspoof` (dsniff) or `bettercap`, `iptables` for forwarding |
| **Technical notes** | Enable IP forwarding: `sysctl net.ipv4.ip_forward=1`. Bidirectional: gateway↔victim. Disable in `deinit`. |
| **GitHub label** | `feature`, `net`, `attack` |
| **GitHub issue** | — |

---

### 4.2 Responder (LLMNR/NetBIOS/mDNS poisoning)

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [B][R] |
| **Description** | Responds to LLMNR, NetBIOS-NS and mDNS queries to capture NTLMv2 hashes from Windows machines. Integration with Responder framework. |
| **Refs — Bruce** | `src/modules/wifi/responder.cpp` |
| **Refs — Raspyjack** | `Responder/` (full fork), `payloads/network/mdns_poison.py`, `payloads/network/llmnr_query_inject.py` |
| **Flint: where to fit** | `tools/net/responder.py` · ShellTool wrapping `Responder.py` |
| **Flint: layer** | tool (ShellTool) |
| **Complexity** | 🟡 Medium |
| **Dependencies** | `Responder` (Python), position on the same network |
| **Technical notes** | Captured hashes in `Responder/logs/`. Integrate loot browser to display hashes. Parameters: interface, active modules. |
| **GitHub label** | `feature`, `net`, `attack` |
| **GitHub issue** | — |

---

### 4.3 DHCP Starvation

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [B][R] |
| **Description** | Exhausts the router's DHCP pool by sending hundreds of requests with fake MACs, preventing new clients from obtaining an IP. |
| **Refs — Bruce** | `src/modules/ethernet/dhcp_starvation.cpp` |
| **Refs — Raspyjack** | `payloads/network/dhcp_starve.py` |
| **Flint: where to fit** | `tools/net/dhcp_starve.py` · uses `yersinia` or `scapy` |
| **Flint: layer** | tool |
| **Complexity** | 🟡 Medium |
| **Dependencies** | `yersinia` or `scapy` |
| **GitHub label** | `feature`, `net`, `attack` |
| **GitHub issue** | — |

---

### 4.4 NTLM Relay

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [R] |
| **Description** | Intercepts NTLM authentications and relays them to other services before they expire — access without cracking the hash. |
| **Refs — Raspyjack** | `payloads/credentials/ntlm_relay.py`, `Responder/tools/` |
| **Flint: where to fit** | `tools/net/ntlm_relay.py` · uses `impacket ntlmrelayx` |
| **Flint: layer** | tool (ShellTool) |
| **Complexity** | 🔴 High |
| **Dependencies** | `impacket`, MITM position |
| **GitHub label** | `feature`, `net`, `attack` |
| **GitHub issue** | — |

---

### 4.5 Packet Sniffer

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [M][B][R] |
| **Description** | Captures packets in real-time on an interface, with BPF filter and display output. Saves PCAP for later analysis. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sniffRaw()` |
| **Refs — Bruce** | `src/modules/wifi/sniffer.cpp` |
| **Refs — Raspyjack** | `payloads/network/pcap_analyzer.py` |
| **Flint: where to fit** | `tools/net/sniffer.py` · uses `tcpdump` as ShellTool |
| **Flint: layer** | tool (ShellTool) |
| **Complexity** | 🟢 Low |
| **Dependencies** | `tcpdump`, monitor mode (for WiFi) |
| **Technical notes** | ShellTool: `tcpdump -i <iface> -w <loot/pcap>`. Display: packet counter + proto stats. |
| **GitHub label** | `feature`, `net`, `recon` |
| **GitHub issue** | — |

---

## 5. Credentials and Hash

### 5.1 Kerberoasting

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [R] |
| **Description** | Requests Kerberos tickets for AD domain service SPNs and extracts TGS hashes for offline cracking. |
| **Refs — Raspyjack** | `payloads/credentials/kerberoast.py` |
| **Flint: where to fit** | `tools/net/kerberoast.py` · uses `impacket GetUserSPNs` |
| **Flint: layer** | tool (ShellTool) |
| **Complexity** | 🔴 High |
| **Dependencies** | `impacket`, AD domain access |
| **GitHub label** | `feature`, `net`, `attack`, `enterprise` |
| **GitHub issue** | — |

---

### 5.2 AD Recon / LDAP Enum

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [R] |
| **Description** | Enumerates users, groups, computers and policies of an Active Directory domain via LDAP. Collects data for BloodHound. |
| **Refs — Raspyjack** | `payloads/reconnaissance/ad_recon.py`, `payloads/reconnaissance/bloodhound_collector.py` |
| **Flint: where to fit** | `tools/net/ad_recon.py` · uses `ldapsearch` or `impacket` |
| **Flint: layer** | tool |
| **Complexity** | 🔴 High |
| **Dependencies** | `ldap-utils` or `impacket`, domain credentials |
| **GitHub label** | `feature`, `net`, `recon`, `enterprise` |
| **GitHub issue** | — |

---

## 6. Bluetooth / BLE

### 6.1 BLE Scan

| Field | Value |
|-------|-------|
| **Status** | ⚠️ Partial |
| **Origin** | [M][B][R] |
| **Description** | Discovers nearby BLE devices, displaying name, MAC address, RSSI and type (AirTag, Flipper, etc). |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sniffBt()` |
| **Refs — Bruce** | `src/modules/ble/blescan.cpp` |
| **Refs — Raspyjack** | `payloads/bluetooth/ble_scanner.py` |
| **Flint: where to fit** | `tools/ble/bluetoothctl.py` (already exists), enrich with type detection |
| **Flint: layer** | tool |
| **Complexity** | 🟢 Low |
| **Dependencies** | `bluetoothctl` or `hcitool`, `bluez` |
| **Technical notes** | Classify device by manufacturer data (Apple=AirTag/iPhone, Flipper=specific UUID). |
| **GitHub label** | `enhancement`, `bluetooth` |
| **GitHub issue** | — |

---

### 6.2 BLE Spam (multi-platform)

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [M][B][R] |
| **Description** | Broadcasts fake BLE beacons that trigger notifications/pop-ups on iOS, Android, Windows and Samsung. Variants per target platform. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `bleSpam()` · types: sourapple, applejuice, swiftpair, samsung, google, flipper |
| **Refs — Bruce** | `src/modules/ble/blespam.cpp` |
| **Refs — Raspyjack** | `payloads/bluetooth/ble_spam.py`, `payloads/bluetooth/ble_beacon_flood.py` |
| **Flint: where to fit** | `tools/ble/ble_spam.py` · uses `bluetoothctl` + HCI raw or `bettercap` BLE |
| **Flint: layer** | tool |
| **Complexity** | 🟡 Medium |
| **Dependencies** | `bluez` with HCI raw access (`CAP_NET_RAW`) |
| **Technical notes** | Each profile uses specific manufacturer data: Apple=`0x004C`, Samsung=`0x0075`, Microsoft Swift Pair=`0x0006`. Use `hcitool cmd` or `btlejack`. |
| **GitHub label** | `feature`, `bluetooth`, `attack` |
| **GitHub issue** | — |

---

### 6.3 Apple AirTag Spoof

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [M] |
| **Description** | Emulates an Apple AirTag by broadcasting FindMy beacons. Can be used for tracking or to test anti-stalking alerts. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `spoofAT()` |
| **Flint: where to fit** | `tools/ble/airtag_spoof.py` |
| **Flint: layer** | tool |
| **Complexity** | 🟡 Medium |
| **Dependencies** | `bluez`, HCI raw |
| **GitHub label** | `feature`, `bluetooth` |
| **GitHub issue** | — |

---

### 6.4 BLE MITM

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [R] |
| **Description** | Intercepts BLE communication between two devices, allowing reading and modification of GATT characteristics. |
| **Refs — Raspyjack** | `payloads/bluetooth/ble_mitm.py` |
| **Flint: where to fit** | `tools/ble/ble_mitm.py` · uses `ubertooth` or `btlejack` |
| **Flint: layer** | tool |
| **Complexity** | 🔴 High |
| **Dependencies** | `ubertooth` (hardware) or `btlejack`, `btmon` |
| **GitHub label** | `feature`, `bluetooth`, `attack` |
| **GitHub issue** | — |

---

### 6.5 BLE Skimmer Detection

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [M][R] |
| **Description** | Identifies fraudulent card readers (gas pump skimmers) by the characteristic BLE signature they emit. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sniffSkim()` |
| **Refs — Raspyjack** | `payloads/utils/skimmer_scanner.py` |
| **Flint: where to fit** | `tools/ble/skimmer_detect.py` |
| **Flint: layer** | tool |
| **Complexity** | 🟢 Low |
| **Dependencies** | `bluetoothctl` |
| **Technical notes** | Filter by known skimmer names: `HC-05`, `RNBT-*`, `HC-06`. Compare manufacturer data. |
| **GitHub label** | `feature`, `bluetooth`, `defense` |
| **GitHub issue** | — |

---

## 7. NFC / RFID

### 7.1 NFC Tag Read

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [B][R] |
| **Description** | Reads any NFC tag (NDEF, Mifare Classic, Ultralight, DESFire, EMV) and displays type, UID and data. |
| **Refs — Bruce** | `src/modules/rfid/nfcread.cpp` · modules: PN532, RC522, ST25R3916 |
| **Refs — Raspyjack** | `payloads/nfc_rfid/nfc_reader.py`, `payloads/nfc_rfid/_nfc_driver.py` |
| **Flint: where to fit** | `tools/nfc/nfc_read.py` · HAL: `nfc_read() -> dict` |
| **Flint: layer** | both (new `tools/nfc/` category, new HAL methods) |
| **Complexity** | 🟡 Medium |
| **Dependencies** | `libnfc`, `nfcpy` (Python), NFC hardware (ACR122U, PN532 USB) |
| **Technical notes** | Create `flint/hal/base.py` → `nfc_read()`, `nfc_write(data)`, `nfc_emulate(uid)`. Mock returns fake tag. |
| **GitHub label** | `feature`, `nfc`, `new-hal` |
| **GitHub issue** | — |

---

### 7.2 NFC Tag Clone

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [B][R] |
| **Description** | Reads an NFC tag and writes all data to another compatible tag (clone). Supports Mifare Classic with key attack. |
| **Refs — Bruce** | `src/modules/rfid/clone.cpp` |
| **Refs — Raspyjack** | `payloads/nfc_rfid/nfc_cloner.py`, `payloads/nfc_rfid/nfc_crack.py` |
| **Flint: where to fit** | `tools/nfc/nfc_clone.py` |
| **Flint: layer** | tool |
| **Complexity** | 🔴 High — Mifare requires key cracking |
| **Dependencies** | `libnfc`, `mfoc` (Mifare offline crack), `nfcpy` |
| **GitHub label** | `feature`, `nfc`, `attack` |
| **GitHub issue** | — |

---

### 7.3 EMV Read (bank cards)

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [B][R] |
| **Description** | Reads public data from NFC bank cards: PAN (number), expiry date, transaction history. |
| **Refs — Bruce** | `src/modules/rfid/emv.cpp` |
| **Refs — Raspyjack** | `payloads/nfc_rfid/nfc_emv.py` |
| **Flint: where to fit** | `tools/nfc/emv_read.py` · uses `nfcpy` + `emv-utils` |
| **Flint: layer** | tool |
| **Complexity** | 🟡 Medium |
| **Dependencies** | `nfcpy`, `emv-utils` |
| **GitHub label** | `feature`, `nfc` |
| **GitHub issue** | — |

---

## 8. IR — Infrared

### 8.1 TV-B-Gone (turn off TVs)

| Field | Value |
|-------|-------|
| **Status** | ✅ Implemented |
| **Origin** | [B] |
| **Description** | Sequentially transmits power-off codes for hundreds of TV, monitor and projector models. |
| **Refs — Bruce** | `src/modules/ir/tvbgone.cpp` · code database in `sd_files/infrared/` |
| **Flint: where to fit** | `tools/ir/tvbgone.py` · HAL: `ir_send()` (already exists) |
| **Flint: layer** | tool |
| **Complexity** | 🟢 Low |
| **Dependencies** | IR TX hardware (`lirc` or direct GPIO), `flint/hal/base.py` → `ir_send()` (already exists) |
| **Technical notes** | Signal database in `.ir` (Flipper) or LIRC `.conf` format. Convert and include in `tools/ir/data/`. |
| **GitHub label** | `feature`, `ir` |
| **GitHub issue** | — |

---

### 8.2 IR Learn (learn commands)

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [B] |
| **Description** | Receives and decodes an IR signal, identifying the protocol (NEC, SIRC, RC5, Samsung32, etc) and recording it for replay. |
| **Refs — Bruce** | `src/modules/ir/irread.cpp` · supported protocols: NEC, NECext, SIRC, SIRC15, SIRC20, Samsung32, RC5, RC5X, RC6 |
| **Flint: where to fit** | `tools/ir/ir_learn.py` · HAL: `ir_receive()` (already exists) |
| **Flint: layer** | tool |
| **Complexity** | 🟢 Low |
| **Dependencies** | IR RX hardware, `flint/hal/base.py` → `ir_receive()` (already exists) |
| **GitHub label** | `feature`, `ir` |
| **GitHub issue** | — |

---

### 8.3 IR Replay

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [B] |
| **Description** | Retransmits a previously recorded IR signal. Useful for controlling devices without the original remote. |
| **Refs — Bruce** | `src/modules/ir/customir.cpp` · `.ir` files on SD |
| **Flint: where to fit** | `tools/ir/ir_replay.py` · uses files from `loot/ir/` folder |
| **Flint: layer** | tool |
| **Complexity** | 🟢 Low |
| **Dependencies** | `ir_send()` HAL, `storage_get()` |
| **GitHub label** | `feature`, `ir` |
| **GitHub issue** | — |

---

## 9. RF / SubGHz

> **Hardware note:** All RF features require dedicated hardware (CC1101 or similar). On Raspberry Pi this can be covered by SDR (RTL-SDR) for reception and HackRF/YardStick One for transmission.

### 9.1 RF Scan and Copy

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [B] |
| **Description** | Scans a SubGHz frequency, detects transmissions and copies the raw signal for replay. |
| **Refs — Bruce** | `src/modules/rf/rfscan.cpp`, `src/modules/rf/rfrecord.cpp` |
| **Flint: where to fit** | `tools/rf/rf_scan.py` · HAL: `rf_scan(freq) -> bytes`, `rf_transmit(data, freq)` |
| **Flint: layer** | both (new `tools/rf/` category, new HAL methods) |
| **Complexity** | 🔴 High |
| **Dependencies** | SDR (RTL-SDR + `rtl_433`) for RX; YardStick One for TX |
| **Technical notes** | `rtl_433 -f <freq> -F json` as ShellTool for RX. TX via `rfcat` (YardStick) or `hackrf_transfer`. |
| **GitHub label** | `feature`, `rf`, `new-hal` |
| **GitHub issue** | — |

---

### 9.2 RF Bruteforce (garages/gates)

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [B] |
| **Description** | Systematically tests all possible codes for fixed-code garage systems (fixed code, not rolling code). |
| **Refs — Bruce** | `src/modules/rf/rfbrute.cpp` |
| **Refs — Raspyjack** | `payloads/scripts/rf_brute.js` (JavaScript version for Bruce) |
| **Flint: where to fit** | `tools/rf/rf_brute.py` |
| **Flint: layer** | tool |
| **Complexity** | 🔴 High |
| **Dependencies** | SubGHz TX hardware |
| **GitHub label** | `feature`, `rf`, `attack` |
| **GitHub issue** | — |

---

## 10. GPS

### 10.1 Real-time GPS Tracker

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [M][B][R] |
| **Description** | Displays GPS coordinates (lat, lon, alt, accuracy, satellites) in real-time. Logs track with timestamp. |
| **Refs — Marauder** | `esp32_marauder/GpsInterface.cpp` · NMEA types: GPS, GLONASS, Galileo, NavIC, QZSS, BeiDou |
| **Refs — Bruce** | `src/modules/gps/gpstracker.cpp` |
| **Refs — Raspyjack** | `payloads/hardware/gps_live.py`, `payloads/hardware/gps_tracker.py` |
| **Flint: where to fit** | `tools/system/gps_tracker.py` · HAL: `gps_read() -> dict` |
| **Flint: layer** | both |
| **Complexity** | 🟡 Medium |
| **Dependencies** | `gpsd` or serial access `/dev/ttyAMA0`, `gpsd-py3` |
| **Technical notes** | Mock returns fixed coordinates (lat=-23.5, lon=-46.6, "São Paulo"). Real reads `gpsd` via socket or NMEA serial. |
| **GitHub label** | `feature`, `gps`, `new-hal` |
| **GitHub issue** | — |

---

### 10.2 Wigle.net Upload

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [B][R] |
| **Description** | Sends wardriving CSV file to the public Wigle.net database via API. |
| **Refs — Bruce** | `src/modules/gps/wigle.cpp` |
| **Refs — Raspyjack** | `payloads/reconnaissance/WigleStats.py` |
| **Flint: where to fit** | `tools/wifi/wigle_upload.py` · uses `requests` against Wigle API |
| **Flint: layer** | tool |
| **Complexity** | 🟢 Low |
| **Dependencies** | Internet connection, Wigle account, `requests` |
| **GitHub label** | `feature`, `wifi`, `gps` |
| **GitHub issue** | — |

---

## 11. Exfiltration and C2

### 11.1 DNS Tunneling

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [R] |
| **Description** | Exfiltrates data by encoding it in DNS queries to bypass firewalls that block TCP/UDP but allow DNS. |
| **Refs — Raspyjack** | `payloads/exfiltration/dns_tunnel.py` |
| **Flint: where to fit** | `tools/net/dns_tunnel.py` · uses `iodine` or `dnscat2` |
| **Flint: layer** | tool (ShellTool) |
| **Complexity** | 🔴 High |
| **Dependencies** | `iodine` or `dnscat2`, external domain control |
| **GitHub label** | `feature`, `net`, `exfil` |
| **GitHub issue** | — |

---

### 11.2 Reverse Shell Generator

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [R] |
| **Description** | Generates reverse shell commands for various languages/platforms (bash, python, php, nc, powershell). Displays as QR code for easy deployment. |
| **Refs — Raspyjack** | `payloads/remote_access/reverse_shell_gen.py` |
| **Flint: where to fit** | `tools/system/revshell_gen.py` |
| **Flint: layer** | tool |
| **Complexity** | 🟢 Low |
| **Dependencies** | None (local generation) |
| **GitHub label** | `feature`, `utils` |
| **GitHub issue** | — |

---

## 12. BadUSB / HID

### 12.1 BadUSB (DuckyScript)

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [B][R] |
| **Description** | Executes DuckyScript scripts emulating a USB keyboard, automatically injecting keystrokes into the target machine. |
| **Refs — Bruce** | `src/modules/others/badusb.cpp` · scripts in `sd_files/BadUSB and BlueDucky/` |
| **Refs — Raspyjack** | `payloads/usb/hid_injector.py`, `payloads/usb/ducky_library.py` |
| **Flint: where to fit** | `tools/system/badusb.py` · HAL: `hid_inject(script: str)` |
| **Flint: layer** | both |
| **Complexity** | 🟡 Medium |
| **Dependencies** | `usb-gadget` kernel module, Raspberry Pi with OTG |
| **Technical notes** | Requires Pi in USB gadget mode (configfs). DuckyScript parser: `STRING`, `DELAY`, `ENTER`, `GUI`, etc. |
| **GitHub label** | `feature`, `hid`, `new-hal` |
| **GitHub issue** | — |

---

## 13. Evasion and Stealth

### 13.1 MAC Randomization

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [M][B][R] |
| **Description** | Changes the MAC address of the WiFi/Ethernet interface to a random or pre-defined value. |
| **Refs — Marauder** | `esp32_marauder/CommandLine.cpp` → `randapmac`, `randstamac`, `cloneapmac` |
| **Refs — Bruce** | `src/modules/wifi/changemac.cpp` |
| **Refs — Raspyjack** | `payloads/evasion/mac_randomizer.py` |
| **Flint: where to fit** | `tools/net/mac_changer.py` · uses `macchanger` as ShellTool |
| **Flint: layer** | tool (ShellTool) |
| **Complexity** | 🟢 Low |
| **Dependencies** | `macchanger` |
| **Technical notes** | `macchanger -r <iface>` (random) or `macchanger -m <mac> <iface>` (specific). Restore in `deinit`. |
| **GitHub label** | `feature`, `net`, `evasion` |
| **GitHub issue** | — |

---

## 14. SDR (Software Defined Radio)

### 14.1 ADS-B (aircraft tracking)

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [R] |
| **Description** | Receives and decodes ADS-B transponders from aircraft (1090MHz), displaying registration, altitude, speed and position. |
| **Refs — Raspyjack** | `payloads/sdr/sdr_adsb.py` |
| **Flint: where to fit** | `tools/rf/adsb.py` · uses `dump1090-fa` as ShellTool |
| **Flint: layer** | tool (ShellTool) |
| **Complexity** | 🟡 Medium |
| **Dependencies** | RTL-SDR hardware, `dump1090-fa` or `rtl_adsb` |
| **GitHub label** | `feature`, `rf`, `sdr` |
| **GitHub issue** | — |

---

### 14.2 POCSAG Pager Decoder

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [R] |
| **Description** | Decodes pager messages in the POCSAG protocol (~152/462 MHz). Frequently unencrypted. |
| **Refs — Raspyjack** | `payloads/sdr/sdr_pocsag.py` |
| **Flint: where to fit** | `tools/rf/pocsag.py` · uses `rtl_fm` + `multimon-ng` |
| **Flint: layer** | tool |
| **Complexity** | 🟡 Medium |
| **Dependencies** | RTL-SDR, `multimon-ng`, `rtl-sdr` tools |
| **GitHub label** | `feature`, `rf`, `sdr` |
| **GitHub issue** | — |

---

## 15. Interface and Utilities

### 15.1 WebUI / Screen Cast

| Field | Value |
|-------|-------|
| **Status** | ⚠️ Partial |
| **Origin** | [M][B][R] |
| **Description** | Serves the Flint screen via HTTP/WebSocket for remote control from any browser. |
| **Refs — Raspyjack** | `web_server.py`, `device_server.py`, `web/` |
| **Refs — Bruce** | `src/core/webui.cpp` |
| **Flint: where to fit** | `flint/web/server.py` (already exists), `flint/web/screen_cast.py` (already exists) — enhance UI |
| **Flint: layer** | shell |
| **Complexity** | 🟡 Medium |
| **GitHub label** | `enhancement`, `ui` |
| **GitHub issue** | — |

---

### 15.2 Loot Browser

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [R] |
| **Description** | Browser for captured files (handshakes, credentials, PCAPs, NFC dumps) with visualization and export. |
| **Refs — Raspyjack** | `payloads/utils/loot_browser.py`, WebUI `/api/loot/list`, `/api/loot/view` |
| **Flint: where to fit** | `tools/system/loot_browser.py` |
| **Flint: layer** | tool |
| **Complexity** | 🟡 Medium |
| **Dependencies** | `storage_get/set` HAL, file navigation |
| **Technical notes** | Use UP/DOWN to navigate list, OK to view, KEY1 to delete. Loot path: `~/.local/share/flint/loot/`. |
| **GitHub label** | `feature`, `utils` |
| **GitHub issue** | — |

---

### 15.3 QR Code Generator

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [B][R] |
| **Description** | Generates and displays QR codes on the display for any text (URL, credentials, payloads, PIX). |
| **Refs — Bruce** | `src/modules/others/qrcode.cpp` · PIX support |
| **Refs — Raspyjack** | `payloads/utils/qr_generator.py` |
| **Flint: where to fit** | `tools/system/qr_gen.py` · uses `qrcode` Python lib |
| **Flint: layer** | tool |
| **Complexity** | 🟢 Low |
| **Dependencies** | `qrcode[pil]` Python package |
| **Technical notes** | Render QR directly to PIL Image. Input via virtual keyboard or parameter. |
| **GitHub label** | `feature`, `utils` |
| **GitHub issue** | — |

---

### 15.4 HAL: GPS

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [M][B][R] |
| **Description** | New HAL methods for GPS — required for wardriving, tracker and POI. |
| **Flint: where to fit** | `flint/hal/base.py` + `flint/hal/mock/gps.py` + `flint/hal/real/gps.py` |
| **Flint: layer** | hal |
| **Complexity** | 🟡 Medium |
| **Technical notes** | Methods to add: `gps_read() -> dict` (lat, lon, alt, speed, hdop, sats), `gps_is_fixed() -> bool`. Mock: fixed coordinates. Real: `gpsd-py3`. |
| **GitHub label** | `feature`, `hal`, `gps` |
| **GitHub issue** | — |

---

### 15.5 HAL: NFC

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [B][R] |
| **Description** | New HAL methods for NFC — abstracts `libnfc`/`nfcpy` from the rest of the code. |
| **Flint: where to fit** | `flint/hal/base.py` + `flint/hal/mock/nfc.py` + `flint/hal/real/nfc.py` |
| **Flint: layer** | hal |
| **Complexity** | 🟡 Medium |
| **Technical notes** | Methods: `nfc_read() -> dict`, `nfc_write(data: bytes) -> bool`, `nfc_poll() -> dict | None`. Mock returns fake Mifare tag. Real uses `nfcpy`. |
| **GitHub label** | `feature`, `hal`, `nfc` |
| **GitHub issue** | — |

---

### 15.6 HAL: RF (SubGHz)

| Field | Value |
|-------|-------|
| **Status** | 🔲 Planned |
| **Origin** | [B] |
| **Description** | New HAL methods for SubGHz RF transmission/reception — abstracts CC1101, RTL-SDR, HackRF. |
| **Flint: where to fit** | `flint/hal/base.py` + `flint/hal/mock/rf.py` + `flint/hal/real/rf.py` |
| **Flint: layer** | hal |
| **Complexity** | 🔴 High |
| **Technical notes** | Methods: `rf_receive(freq_mhz, duration) -> bytes`, `rf_transmit(data, freq_mhz)`. Real: RTL-SDR via `pyrtlsdr` (RX) + YardStick/HackRF (TX). |
| **GitHub label** | `feature`, `hal`, `rf` |
| **GitHub issue** | — |

---

### 15.7 HAL: HID / BadUSB

| Field | Value |
|-------|-------|
| **Status** | ✅ Implemented |
| **Origin** | [B][R] |
| **Description** | New HAL method for HID injection — abstracts Raspberry Pi USB gadget. |
| **Flint: where to fit** | `flint/hal/base.py` + `flint/hal/mock/hid.py` + `flint/hal/real/hid.py` |
| **Flint: layer** | hal |
| **Complexity** | 🟡 Medium |
| **Technical notes** | Method: `hid_inject(script: str, layout: str = "us")`. Real: writes to `/dev/hidg0` via USB gadget configfs. Mock: logs keystrokes. |
| **GitHub label** | `feature`, `hal`, `hid` |
| **GitHub issue** | — |

---

## 16. New Required Tool Categories

| Category | Directory | Planned tools | GitHub label |
|----------|-----------|---------------|--------------|
| IR | `tools/ir/` | `tvbgone`, `ir_learn`, `ir_replay`, `ir_jammer` | `new-category`, `ir` |
| NFC | `tools/nfc/` | `nfc_read`, `nfc_clone`, `emv_read`, `nfc_brute` | `new-category`, `nfc` |
| RF | `tools/rf/` | `rf_scan`, `rf_brute`, `adsb`, `pocsag`, `rf_jam` | `new-category`, `rf` |
| GPS | integrated in `tools/wifi/` and `tools/system/` | `gps_tracker`, `wardriving`, `wigle_upload` | `gps` |

---

## Priority Summary

### High Priority (foundation for other features)

| # | Feature | Complexity | Depends on |
|---|---------|:----------:|:----------:|
| 1 | HAL: GPS | 🟡 | Wardriving, Tracker |
| 2 | HAL: NFC | 🟡 | All NFC tools |
| 3 | HAL: HID | 🟡 | BadUSB |
| 4 | WPA Handshake Capture | 🟡 | WPA Crack |
| 5 | ARP MITM | 🟡 | DNS Spoof, Responder, Evil Portal |
| 6 | Evil Portal | 🔴 | — |
| 7 | BLE Spam | 🟡 | — |
| 8 | MAC Changer | 🟢 | General evasion |

### Low Complexity (good for beginner contributors)

| # | Feature | Target file |
|---|---------|------------|
| 1 | MAC Changer | `tools/net/mac_changer.py` |
| 2 | QR Code Generator | `tools/system/qr_gen.py` |
| 3 | TV-B-Gone | `tools/ir/tvbgone.py` |
| 4 | Signal Monitor (RSSI) | `tools/wifi/sigmon.py` |
| 5 | Passive Beacon Monitor | `tools/wifi/beacon_monitor.py` |
| 6 | Skimmer Detect | `tools/ble/skimmer_detect.py` |
| 7 | Loot Browser | `tools/system/loot_browser.py` |
| 8 | Reverse Shell Generator | `tools/system/revshell_gen.py` |

---

## Quick Guide for Contributors

### Implement a simple tool (ShellTool)

```
1. Copy tools/net/ping.py as a base
2. Create tools/<category>/<tool_id>.py with @flint_tool
3. Run: python tools/scripts/gen_yaml.py <binary> > tools/<category>/<tool_id>.yaml
4. Edit the YAML: adjust params, descriptions, args_order
5. Add category in flint/shell/categories.py if needed
6. Run: make test  (FLINT_MOCK_HAL=1 pytest)
```

### Implement a tool with new HAL

```
1. Add abstract method in flint/hal/base.py
2. Implement mock in flint/hal/mock/<module>.py (realistic data)
3. Implement real in flint/hal/real/<module>.py
4. Create tool in tools/<category>/<tool_id>.py
5. make test to validate contract
```

### Thread pattern for slow operations

```python
# init() must return in < 16ms — all I/O in a separate thread
def init(self, ctx):
    self._running = True
    threading.Thread(target=self._worker, daemon=True).start()

def deinit(self, ctx):
    self._running = False  # worker checks this flag

def _worker(self):
    while self._running:
        data = self._ctx.hal.some_operation()
        self._result = data
        time.sleep(1.0)
```

---

*Generated on: 2026-05-28 — Sources: ESP32Marauder · Bruce · Raspyjack · flint codebase*
