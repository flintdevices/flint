# Flint Feature Roadmap

> **Last updated:** 2026-05-30

## Legend

| Symbol | Meaning |
|--------|---------|
| ✅ | Implemented |
| ⚠️ | Partial |
| 🔲 | Planned |
| ❌ | Out of scope |
| 🟢 | Low complexity |
| 🟡 | Medium complexity |
| 🔴 | High complexity |

---

## 1. WiFi — Scanning and Reconnaissance

| # | Feature | Status | Complexity | Target file |
|---|---------|--------|:----------:|-------------|
| 1.1 | Access Point Scan | ✅ | — | `tools/wifi/wifi_scan.py` |
| 1.2 | Station/Client Scan | ✅ | 🟡 | `tools/wifi/station_scan.py` |
| 1.3 | Real-time RSSI Monitor | ✅ | 🟢 | `tools/wifi/sigmon.py` |
| 1.4 | Probe Request Capture | ✅ | 🟡 | `tools/wifi/probe_scan.py` |
| 1.5 | Beacon Frame Capture | ✅ | — | `tools/wifi/beacon_monitor.py` |
| 1.6 | PMKID Capture (WPA/WPA2) | ✅ | 🟡 | `tools/wifi/pmkid_capture.py` |
| 1.7 | WPA Handshake Capture | ✅ | 🟡 | `tools/wifi/handshake_capture.py` |
| 1.8 | Wardriving (WiFi + GPS) | 🔲 | 🔴 | `tools/wifi/wardriving.py` |
| 1.9 | Host Network Port Scan | ✅ | — | `tools/net/nmap.py` |
| 1.10 | MAC Tracking | ✅ | — | `tools/wifi/mac_tracker.py` |
| 1.11 | Evil Twin / Pineapple Detection | ✅ | — | `tools/wifi/evil_twin_detect.py` |
| 1.12 | Multi-SSID Probe Tracker | ✅ | 🟡 | `tools/wifi/multissid_tracker.py` |
| 1.13 | Packet Rate / Channel Activity Monitor | ✅ | 🟢 | `tools/wifi/packet_monitor.py` |
| 1.14 | Pwnagotchi Detector | ✅ | 🟡 | `tools/wifi/pwnagotchi.py` |
| 1.15 | EAPOL Sniff / Active EAPOL Injection | ✅ | 🔴 | `tools/wifi/eapol_inject.py` |
| 1.16 | Wardriving Replay / SSID Pool | 🔲 | 🟡 | `tools/wifi/wardriving_replay.py` |

---

## 2. WiFi — Attacks

| # | Feature | Status | Complexity | Target file |
|---|---------|--------|:----------:|-------------|
| 2.1 | Deauth (generic and targeted) | ✅ | — | `tools/wifi/wifi_deauth.py` |
| 2.2 | Beacon Spam | ✅ | — | `tools/wifi/beacon_spam.py` |
| 2.3 | Karma Attack | ✅ | — | `tools/wifi/karma.py` |
| 2.4 | Evil Twin + Deauth | ✅ | — | `tools/wifi/evil_twin.py` |
| 2.5 | WPA Cracking (local) | ✅ | — | `tools/wifi/wpa_crack.py` |
| 2.6 | WPS Pixie Dust | ✅ | 🟡 | `tools/wifi/wps_attack.py` |
| 2.7 | SAE Commit Flood (WPA3 DoS) | 🔲 | 🔴 | `tools/wifi/wpa3_dos.py` |
| 2.8 | CSA Attack | 🔲 | 🔴 | `tools/wifi/csa_attack.py` |
| 2.9 | Quiet Time Attack | 🔲 | 🔴 | `tools/wifi/quiet_attack.py` |
| 2.10 | Association Sleep Attack | 🔲 | 🔴 | `tools/wifi/assoc_sleep.py` |
| 2.11 | Bad Msg Attack | 🔲 | 🔴 | `tools/wifi/bad_msg.py` |
| 2.12 | WPA Enterprise Evil Twin | 🔲 | 🔴 | `tools/wifi/wpa_enterprise_evil.py` |
| 2.13 | CIW Zeroclick — SSID Injection Tester | 🔲 | 🟡 | `tools/wifi/ciw_zeroclick.py` |

---

## 3. Evil Portal / Captive Portal

| # | Feature | Status | Complexity | Target file |
|---|---------|--------|:----------:|-------------|
| 3.1 | Evil Portal with credential capture | ✅ | — | `tools/wifi/evil_portal.py` |
| 3.2 | DNS Spoof (multi-site) | ✅ | 🟡 | `tools/net/dns_spoof.py` |
| 3.3 | WiFi Dead Drop | ✅ | 🟡 | `tools/wifi/dead_drop.py` |

---

## 4. Network — MITM and Attacks

| # | Feature | Status | Complexity | Target file |
|---|---------|--------|:----------:|-------------|
| 4.1 | ARP MITM | 🔲 | 🟡 | `tools/net/arp_mitm.py` |
| 4.2 | Responder (LLMNR/NetBIOS/mDNS poisoning) | 🔲 | 🟡 | `tools/net/responder.py` |
| 4.3 | DHCP Starvation | 🔲 | 🟡 | `tools/net/dhcp_starve.py` |
| 4.4 | NTLM Relay | 🔲 | 🔴 | `tools/net/ntlm_relay.py` |
| 4.5 | Packet Sniffer | 🔲 | 🟢 | `tools/net/sniffer.py` |
| 4.6 | MAC Flooding (Ethernet) | 🔲 | 🟡 | `tools/net/mac_flood.py` |
| 4.7 | SOCKS4 Proxy Server | 🔲 | 🟡 | `tools/net/socks_proxy.py` |
| 4.8 | VLAN Hopper | 🔲 | 🔴 | `tools/net/vlan_hopper.py` |
| 4.9 | STP Root Bridge Takeover | 🔲 | 🔴 | `tools/net/stp_takeover.py` |
| 4.10 | HSRP Takeover | 🔲 | 🔴 | `tools/net/hsrp_takeover.py` |
| 4.11 | IPv6 Rogue Router Advertisement | 🔲 | 🟡 | `tools/net/ipv6_ra.py` |
| 4.12 | CDP/LLDP Spoof | 🔲 | 🟡 | `tools/net/cdp_spoof.py` |
| 4.13 | USB Ethernet MITM | 🔲 | 🔴 | `tools/net/usb_ethernet_mitm.py` |

---

## 5. Credentials and Hash

| # | Feature | Status | Complexity | Target file |
|---|---------|--------|:----------:|-------------|
| 5.1 | Kerberoasting | 🔲 | 🔴 | `tools/net/kerberoast.py` |
| 5.2 | AD Recon / LDAP Enum | 🔲 | 🔴 | `tools/net/ad_recon.py` |
| 5.3 | Pass the Hash | 🔲 | 🔴 | `tools/net/pass_the_hash.py` |
| 5.4 | Default Credentials Scanner | 🔲 | 🟡 | `tools/net/default_creds.py` |
| 5.5 | Credential Sniffer (HTTP/FTP/SMTP) | 🔲 | 🟡 | `tools/net/cred_sniffer.py` |

---

## 6. Bluetooth / BLE

| # | Feature | Status | Complexity | Target file |
|---|---------|--------|:----------:|-------------|
| 6.1 | BLE Scan | ⚠️ | 🟢 | `tools/ble/bluetoothctl.py` |
| 6.2 | BLE Spam (multi-platform) | 🔲 | 🟡 | `tools/ble/ble_spam.py` |
| 6.3 | Apple AirTag Spoof | 🔲 | 🟡 | `tools/ble/airtag_spoof.py` |
| 6.4 | BLE MITM | 🔲 | 🔴 | `tools/ble/ble_mitm.py` |
| 6.5 | BLE Skimmer Detection | 🔲 | 🟢 | `tools/ble/skimmer_detect.py` |
| 6.6 | Bluetooth Classic Scan | 🔲 | 🟢 | `tools/ble/bt_classic_scan.py` |
| 6.7 | Bluetooth Audio Injection | 🔲 | 🟡 | `tools/ble/bt_audio_inject.py` |
| 6.8 | Bluetooth L2CAP Ping Flood | 🔲 | 🟢 | `tools/ble/bt_dos.py` |
| 6.9 | BLE Replay | 🔲 | 🟡 | `tools/ble/ble_replay.py` |
| 6.10 | WhisperPair — CVE-2025-36911 | 🔲 | 🔴 | `tools/ble/whisperpair.py` |
| 6.11 | Ninebot / E-Scooter BLE Tuning | 🔲 | 🟡 | `tools/ble/ninebot_tune.py` |

---

## 7. NFC / RFID

| # | Feature | Status | Complexity | Target file |
|---|---------|--------|:----------:|-------------|
| 7.1 | NFC Tag Read | 🔲 | 🟡 | `tools/nfc/nfc_read.py` |
| 7.2 | NFC Tag Clone | 🔲 | 🔴 | `tools/nfc/nfc_clone.py` |
| 7.3 | EMV Read (bank cards) | 🔲 | 🟡 | `tools/nfc/emv_read.py` |
| 7.4 | RFID 125kHz Read/Clone | 🔲 | 🟡 | `tools/nfc/rfid125.py` |
| 7.5 | NFC Amiibo Emulator | 🔲 | 🟡 | `tools/nfc/nfc_amiibo.py` |
| 7.6 | SRIX4K / SRIX512 Tool | 🔲 | 🟡 | `tools/nfc/srix_tool.py` |
| 7.7 | Chameleon Emulator Integration | 🔲 | 🟡 | `tools/nfc/chameleon.py` |
| 7.8 | NFC Fuzzer | 🔲 | 🟡 | `tools/nfc/nfc_fuzzer.py` |
| 7.9 | NFC NDEF Writer | 🔲 | 🟢 | `tools/nfc/nfc_ndef_writer.py` |
| 7.10 | NFC Transit Card Library (37 parsers) | 🔲 | 🔴 | `tools/nfc/nfc_transit.py` |
| 7.11 | NFC Gallagher Access Card Decoder | 🔲 | 🟡 | `tools/nfc/parsers/gallagher.py` |
| 7.12 | NFC FeliCa Support | 🔲 | 🟡 | `tools/nfc/nfc_felica.py` |
| 7.13 | NFC Extended Protocol Support | 🔲 | 🟡 | `tools/nfc/nfc_extended.py` |
| 7.14 | NFC APDU Shell | 🔲 | 🟡 | `tools/nfc/nfc_apdu.py` |
| 7.15 | LFRFID Raw Read / Emulate | 🔲 | 🔴 | `tools/nfc/rfid125_raw.py` |
| 7.16 | LFRFID T5577 Write and Clear | 🔲 | 🟡 | `tools/nfc/rfid125_write.py` |
| 7.17 | LFRFID Password Protection | 🔲 | 🟡 | `tools/nfc/rfid125_crack.py` |

---

## 8. IR — Infrared

| # | Feature | Status | Complexity | Target file |
|---|---------|--------|:----------:|-------------|
| 8.1 | TV-B-Gone (turn off TVs) | ✅ | 🟢 | `tools/ir/tvbgone.py` |
| 8.2 | IR Learn | 🔲 | 🟢 | `tools/ir/ir_learn.py` |
| 8.3 | IR Replay | 🔲 | 🟢 | `tools/ir/ir_replay.py` |
| 8.4 | IR Jammer | 🔲 | 🟢 | `tools/ir/ir_jammer.py` |
| 8.5 | IR Universal Remote Hub | 🔲 | 🟡 | `tools/ir/ir_universal.py` |
| 8.6 | IR Universal Remote from Custom File | 🔲 | 🟢 | `tools/ir/ir_remote.py` |
| 8.7 | IR Samsung Remote | 🔲 | 🟢 | `tools/ir/data/samsung.ir` |

---

## 9. RF / SubGHz

| # | Feature | Status | Complexity | Target file |
|---|---------|--------|:----------:|-------------|
| 9.1 | RF Scan and Copy | ✅ | 🔴 | `tools/rf/rf_scan.py` |
| 9.2 | RF Bruteforce (garages/gates) | 🔲 | 🔴 | `tools/rf/rf_brute.py` |
| 9.3 | RF Jammer | 🔲 | 🔴 | `tools/rf/rf_jammer.py` |
| 9.4 | RF Spectrum Analyzer | 🔲 | 🔴 | `tools/rf/rf_spectrum.py` |
| 9.5 | RF Listen / Replay | 🔲 | 🔴 | `tools/rf/rf_replay.py` |
| 9.6 | NRF24 Jammer / MouseJack | ✅ | 🔴 | `tools/rf/nrf24_mousejack.py` |
| 9.7 | LoRa Radio | ✅ | 🔴 | `tools/rf/lora_radio.py` |
| 9.8 | SubGHz Chat | 🔲 | 🟡 | `tools/rf/subghz_chat.py` |
| 9.9 | SubGHz Frequency Analyzer | 🔲 | 🟡 | `tools/rf/rf_freq_analyzer.py` |
| 9.10 | SubGHz Raw Decoder (Offline) | 🔲 | 🟡 | `tools/rf/subghz_decode.py` |
| 9.11 | SubGHz + GPS Wardriving | 🔲 | 🔴 | `tools/rf/subghz_wardriving.py` |
| 9.12 | SubGHz Signal Generator | 🔲 | 🔴 | `tools/rf/subghz_gen.py` |

---

## 10. SDR (Software Defined Radio)

| # | Feature | Status | Complexity | Target file |
|---|---------|--------|:----------:|-------------|
| 10.1 | ADS-B (aircraft tracking) | 🔲 | 🟡 | `tools/rf/adsb.py` |
| 10.2 | POCSAG Pager Decoder | 🔲 | 🟡 | `tools/rf/pocsag.py` |
| 10.3 | SubGHz SDR Suite | 🔲 | 🔴 | `tools/rf/sdr_suite.py` |
| 10.4 | FM Radio Transmitter | 🔲 | 🟡 | `tools/rf/fm_transmit.py` |

---

## 11. GPS

| # | Feature | Status | Complexity | Target file |
|---|---------|--------|:----------:|-------------|
| 11.1 | Real-time GPS Tracker | 🔲 | 🟡 | `tools/system/gps_tracker.py` |
| 11.2 | Wigle.net Upload | 🔲 | 🟢 | `tools/wifi/wigle_upload.py` |

---

## 12. Exfiltration and C2

| # | Feature | Status | Complexity | Target file |
|---|---------|--------|:----------:|-------------|
| 12.1 | DNS Tunneling | 🔲 | 🔴 | `tools/net/dns_tunnel.py` |
| 12.2 | Reverse Shell Generator | 🔲 | 🟢 | `tools/system/revshell_gen.py` |
| 12.3 | ICMP Tunnel | 🔲 | 🔴 | `tools/net/icmp_tunnel.py` |
| 12.4 | BLE Exfiltration | 🔲 | 🟡 | `tools/ble/ble_exfil.py` |
| 12.5 | Auto Loot Exfil | 🔲 | 🟡 | `tools/system/loot_exfil.py` |

---

## 13. BadUSB / HID

| # | Feature | Status | Complexity | Target file |
|---|---------|--------|:----------:|-------------|
| 13.1 | BadUSB (DuckyScript) | ⚠️ | 🟡 | `tools/system/badusb.py` |
| 13.2 | USB Keylogger | 🔲 | 🔴 | `tools/system/usb_keylogger.py` |
| 13.3 | BadUSB Detector | 🔲 | 🟡 | `tools/system/badusb_detector.py` |
| 13.4 | Auto-Clicker | 🔲 | 🟡 | `tools/system/clicker.py` |
| 13.5 | U2F / FIDO2 Emulator | 🔲 | 🔴 | `tools/system/u2f_emulator.py` |
| 13.6 | BadUSB via BLE (BadKB) | 🔲 | 🔴 | `tools/system/badusb_ble.py` |
| 13.7 | Mouse Jiggler (USB/BLE) | 🔲 | 🟡 | `tools/system/mouse_jiggler.py` |
| 13.8 | BLE HID Keyboard / Media Controller | 🔲 | 🟡 | `tools/system/ble_hid.py` |

---

## 14. Evasion and Stealth

| # | Feature | Status | Complexity | Target file |
|---|---------|--------|:----------:|-------------|
| 14.1 | MAC Randomization | 🔲 | 🟢 | `tools/net/mac_changer.py` |
| 14.2 | Log Cleaner | 🔲 | 🟢 | `tools/system/log_cleaner.py` |
| 14.3 | Stealth Mode | 🔲 | 🟡 | `tools/system/stealth_mode.py` |
| 14.4 | Traffic Shaper / Timing Evasion | 🔲 | 🟡 | `tools/system/traffic_shaper.py` |

---

## 15. Reconnaissance — Advanced

| # | Feature | Status | Complexity | Target file |
|---|---------|--------|:----------:|-------------|
| 15.1 | CCTV / Camera Scanner | ✅ | 🟡 | `tools/net/cctv_scanner.py` |
| 15.2 | SMB Recon | 🔲 | 🟡 | `tools/net/smb_recon.py` |
| 15.3 | Wall of Flippers | 🔲 | 🟡 | `tools/ble/wall_of_flippers.py` |
| 15.4 | Ray-Ban Meta Smart Glasses Detector | 🔲 | 🟢 | `tools/ble/glasses_detector.py` |
| 15.5 | AirTag Monitor | 🔲 | 🟢 | `tools/ble/airtag_monitor.py` |

---

## 16. AI / ML

| # | Feature | Status | Complexity | Target file |
|---|---------|--------|:----------:|-------------|
| 16.1 | Network Anomaly Detector | ✅ | 🔴 | `tools/system/anomaly_detector.py` |

---

## 17. Interface and Utilities

| # | Feature | Status | Complexity | Target file |
|---|---------|--------|:----------:|-------------|
| 17.1 | WebUI / Screen Cast | ⚠️ | — | `flint/web/` |
| 17.2 | Loot Browser | 🔲 | 🟡 | `tools/system/loot_browser.py` |
| 17.3 | QR Code Generator | 🔲 | 🟢 | `tools/system/qr_gen.py` |
| 17.4 | QR Code Scanner | 🔲 | 🟢 | `tools/system/qr_scan.py` |
| 17.5 | Audio Player / Recorder | 🔲 | 🟡 | `tools/system/audio_player.py` |
| 17.6 | System Monitor | ✅ | 🟢 | `tools/system/sysmon.py` |
| 17.7 | Serial Terminal | 🔲 | 🟢 | `tools/system/serial_terminal.py` |
| 17.8 | Morse Code | 🔲 | 🟢 | `tools/others/morse_code.py` |
| 17.9 | Timer / Stopwatch | 🔲 | 🟢 | `tools/others/timer.py` |
| 17.10 | Password Generator | 🔲 | 🟢 | `tools/system/password_gen.py` |
| 17.11 | Games | ⚠️ | 🟡 | `tools/games/` |
| 17.12 | JavaScript Scripting Engine | ✅ | 🔴 | `tools/system/js_runner.py` |

---

## 18. GPIO / Hardware Interface

| # | Feature | Status | Complexity | Target file |
|---|---------|--------|:----------:|-------------|
| 18.1 | I2C Device Scanner | 🔲 | 🟢 | `tools/system/i2c_scan.py` |
| 18.2 | I2C SFP Module Reader | 🔲 | 🟡 | `tools/system/sfp_reader.py` |
| 18.3 | USB-UART Bridge | 🔲 | 🟡 | `tools/system/usb_uart.py` |

---

## 19. FindMy / Apple Ecosystem

| # | Feature | Status | Complexity | Target file |
|---|---------|--------|:----------:|-------------|
| 19.1 | Apple FindMy Beacon (Configurable) | 🔲 | 🟡 | `tools/ble/findmy_beacon.py` |

---

## Priority Summary

### Critical Gaps in "Implemented" Features

| Feature | Gap |
|---------|-----|
| TV-B-Gone | 17 codes implemented vs ~279 in full database (94% missing) |
| BLE Scan | Missing AirTag, Flipper, Meta Ray-Ban detection |
| PMKID Capture | Only passive; active injection mode missing |
| BadUSB | HAL exists but no file browser/selector UI |
| WebUI | Partial — needs richer UI |

### High Priority (foundations for other features)

| # | Feature | Complexity | Blocks |
|---|---------|:----------:|--------|
| 1 | HAL: GPS | 🟡 | Wardriving, GPS Tracker |
| 2 | HAL: NFC | 🟡 | All NFC tools |
| 3 | HAL: RF SubGHz | 🔴 | All RF tools |
| 4 | TV-B-Gone code expansion | 🟢 | — |
| 5 | ARP MITM | 🟡 | DNS Spoof, Responder |
| 6 | BLE Spam | 🟡 | — |
| 7 | MAC Changer | 🟢 | General evasion |
| 8 | BadUSB UI tool | 🟡 | HAL: HID (exists) |

### Good for First-Time Contributors

| # | Feature | Target file |
|---|---------|------------|
| 1 | MAC Changer | `tools/net/mac_changer.py` |
| 2 | QR Code Generator | `tools/system/qr_gen.py` |
| 3 | IR Jammer | `tools/ir/ir_jammer.py` |
| 4 | IR Learn | `tools/ir/ir_learn.py` |
| 5 | IR Replay | `tools/ir/ir_replay.py` |
| 6 | BLE Skimmer Detect | `tools/ble/skimmer_detect.py` |
| 7 | Loot Browser | `tools/system/loot_browser.py` |
| 8 | Reverse Shell Generator | `tools/system/revshell_gen.py` |
| 9 | System Monitor | `tools/system/sysmon.py` |
| 10 | Serial Terminal | `tools/system/serial_terminal.py` |
| 11 | BT L2CAP Flood | `tools/ble/bt_dos.py` |
| 12 | TV-B-Gone expansion | `tools/ir/data/tvbgone.ir` |
| 13 | Wigle Upload | `tools/wifi/wigle_upload.py` |
| 14 | Log Cleaner | `tools/system/log_cleaner.py` |
| 15 | Timer | `tools/system/timer.py` |
| 16 | Password Generator | `tools/system/password_gen.py` |
| 17 | I2C Scanner | `tools/system/i2c_scan.py` |
| 18 | IR Universal from File | `tools/ir/ir_remote.py` |
| 19 | Samsung IR data file | `tools/ir/data/samsung.ir` |
