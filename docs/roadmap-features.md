# Flint Feature Roadmap — ESP32Marauder · Bruce · Raspyjack

> Este documento cataloga todos os recursos encontrados nos três projetos de referência.
> O objetivo é disponibilizar no Flint o maior número possível dessas funcionalidades.
>
> **Status:** `🔲 Planejado` · `🔄 Em progresso` · `✅ Implementado` · `⚠️ Parcial` · `❌ Fora de escopo`

---

## Legenda de Origem

| Símbolo | Projeto |
|---------|---------|
| **[M]** | ESP32Marauder |
| **[B]** | Bruce (ESP32 firmware) |
| **[R]** | Raspyjack (Raspberry Pi) |

---

## 1. WiFi — Scanning e Reconhecimento

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| Scan de Access Points (todos os canais) | [M][B][R] | 🔲 | `scanall` no Marauder |
| Scan de Stations/Clientes | [M][B][R] | 🔲 | |
| Monitoramento de força de sinal em tempo real | [M][B] | 🔲 | `sigmon` |
| Contagem de pacotes | [M] | 🔲 | `packetcount` |
| Scan furtivo ARP | [R] | 🔲 | `arp_scan_stealth.py` |
| Wardriving (WiFi + GPS) | [M][B][R] | 🔲 | Requer módulo GPS |
| Captura de Beacon frames | [M][B] | 🔲 | `sniffbeacon` |
| Captura de Probe Requests | [M][B][R] | 🔲 | `sniffprobe` / `wifi_probe_dump.py` |
| Raw packet capture | [M][B] | 🔲 | `sniffraw` |
| Detecção de frames Deauth | [M][B] | 🔲 | `sniffdeauth` |
| Captura PMKID (WPA/WPA2) | [M][B][R] | 🔲 | `sniffpmkid` / `pmkid_grab.py` |
| Captura SAE Commits (WPA3) | [M] | 🔲 | `sniffsae` |
| Detecção de Evil Twin / Pineapple | [M][R] | 🔲 | `sniffpinescan` |
| Detecção de redes com múltiplos SSIDs suspeitos | [M] | 🔲 | `sniffmultissid` |
| Captura de WPA Handshake | [B][R] | 🔲 | `handshake_hunter.py` |
| Estatísticas de AP e Clientes | [R] | 🔲 | `ap_hackstats.py`, `client_hackstats.py` |
| WiFi Survey (levantamento completo) | [R] | 🔲 | `wifi_survey.py` |
| Alertas WiFi em tempo real | [R] | 🔲 | `wifi_alert.py` |
| Scan de hosts com ARP + TCP | [B][R] | 🔲 | |
| Análise por canal (Channel Activity) | [M][B] | 🔲 | |
| Ping Scan | [M] | 🔲 | `pingscan` |
| Port Scan (SSH, HTTP, HTTPS, RDP…) | [M][B][R] | 🔲 | `portscan` |
| MAC Tracking | [M] | 🔲 | `mactrack` |
| Recuperação de senhas WiFi armazenadas | [B] | 🔲 | `WiFi Pass Recovery` |
| Detecção de skimmers (NRF24/BLE) | [M][R] | 🔲 | `sniffskim` / `skimmer_scanner.py` |

---

## 2. WiFi — Ataques

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| Deauth simples | [M][B][R] | 🔲 | |
| Deauth direcionado (AP/STA específico) | [M][B][R] | 🔲 | |
| Deauth flood (múltiplos alvos) | [M][B][R] | 🔲 | |
| Beacon Spam genérico | [M][B][R] | 🔲 | |
| Beacon Spam com SSIDs cômicos | [M] | 🔲 | "FBI Van", "Abraham Linksys", etc. |
| Beacon Spam Rickroll | [M] | 🔲 | |
| Karma Attack (responde qualquer SSID) | [M][B][R] | 🔲 | |
| Evil Twin / Clone AP | [B][R] | 🔲 | |
| Deauth + Clone simultâneo | [B] | 🔲 | |
| WPA Enterprise Evil AP | [R] | 🔲 | `wpa_enterprise_evil.py` |
| SSID Injection (CIW Zeroclick) | [R] | 🔲 | `ciw_zeroclick.py` |
| SAE Commit Flood (WPA3 DoS) | [M] | 🔲 | `sae` |
| Channel Switch Announcement (CSA) | [M] | 🔲 | `csa` |
| Quiet Time frames | [M] | 🔲 | `quiet` |
| EAPOL Bad Messages | [M] | 🔲 | `badmsg` |
| Association Sleep frames | [M] | 🔲 | `sleep` |
| WPS Pixie Dust | [R] | 🔲 | `wps_pixie.py` |
| NetCut (ARP Spoofing / MAC Flooding) | [B][R] | 🔲 | |
| Brucegotchi / Raspygotchi (captura automática WPA) | [B][R] | 🔲 | `brucegotchi` / `raspygotchi.py` |
| ESP-NOW MITM / Evil Master | [R] | 🔲 | `espnow_evil_master.py` |
| WPA Cracking local | [B][R] | 🔲 | `wpa_cracker.py` |

---

## 3. Evil Portal / Captive Portal

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| Evil Portal básico (serve HTML customizado) | [M][B][R] | 🔲 | |
| Captura de credenciais via portal | [M][B][R] | 🔲 | |
| Portal com deauth forçado | [M][B] | 🔲 | |
| Modo verificação de senha | [B] | 🔲 | |
| Modo automático / background | [B] | 🔲 | |
| 84+ templates de portais HTML | [R] | 🔲 | |
| DNS Spoof + Portal (86+ sites fake) | [R] | 🔲 | `DNSSpoof/sites/` |
| Configuração de endpoints de credenciais | [B] | 🔲 | rename `/creds`, `/ssid` |
| Gateway IP configurável | [B] | 🔲 | |
| Modo Single/Multi senha | [B] | 🔲 | |
| Clone de portal detectado | [B] | 🔲 | `Clone Portal` |
| Dead Drop (compartilhamento WiFi sigiloso) | [R] | 🔲 | `dead_drop.py` |

---

## 4. Network — MITM e Ataques de Rede

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| ARP MITM | [B][R] | 🔲 | `arp_mitm.py` |
| ARP DoS | [R] | 🔲 | `arp_dos.py` |
| DNS Hijacking | [B][R] | 🔲 | `dns_hijack.py` |
| DNS Spoofing (multi-site) | [R] | 🔲 | `dns_spoof/` |
| mDNS Poisoning | [B][R] | 🔲 | |
| LLMNR/NetBIOS Poisoning (Responder) | [B][R] | 🔲 | |
| NBNS Spoofing | [R] | 🔲 | `nbns_spoof.py` |
| DHCP Snooping | [R] | 🔲 | `dhcp_snoop.py` |
| DHCP Starvation | [B][R] | 🔲 | |
| Rogue DHCPv6 | [R] | 🔲 | `dhcpv6_rogue.py` |
| IPv6 Router Advertisement Attack | [R] | 🔲 | `ipv6_ra_attack.py` |
| HSRP Takeover | [R] | 🔲 | `hsrp_takeover.py` |
| ICMP Redirect | [R] | 🔲 | `icmp_redirect.py` |
| CDP Spoofing (Cisco) | [R] | 🔲 | `cdp_spoof.py` |
| LLDP Recon | [R] | 🔲 | `lldp_recon.py` |
| IGMP Snooping | [R] | 🔲 | `igmp_snoop.py` |
| NAC Bypass | [R] | 🔲 | `nac_bypass.py` |
| Sniffer de pacotes em tempo real | [M][B][R] | 🔲 | |
| HTTP Credential Sniffer | [R] | 🔲 | `http_cred_sniffer.py` |
| Multi-protocol sniffer | [R] | 🔲 | `cred_sniffer_multi.py` |
| PCAP capture e análise | [M][R] | 🔲 | exporta `.pcap` |
| Packet Replay | [R] | 🔲 | `packet_replay.py` |
| WireGuard VPN Tunnel | [B] | 🔲 | |
| SOCKS4 Proxy | [B] | 🔲 | |
| Telnet Grabber | [R] | 🔲 | |
| MAC Flooding (switch) | [B][R] | 🔲 | |
| DHCP Starvation (Ethernet) | [B] | 🔲 | requer W5500 |
| Responder integrado (SMB/HTTP/NTLM) | [B][R] | 🔲 | |

---

## 5. Credenciais e Hash

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| NTLM Relay | [R] | 🔲 | `ntlm_relay.py` |
| NTLM Cracking | [R] | 🔲 | `ntlm_cracker.py` |
| Pass-the-Hash | [R] | 🔲 | `pass_the_hash.py` |
| Kerberoasting | [R] | 🔲 | `kerberoast.py` |
| SSH Bruteforce | [R] | 🔲 | `ssh_bruteforce.py` |
| FTP Bruteforce | [R] | 🔲 | `ftp_bruteforce.py` |
| Default Credentials Scanner | [R] | 🔲 | `default_creds_scanner.py` |
| SNMP Walk / Enumeration | [R] | 🔲 | `snmp_walk.py` |
| Handshake sanitizer + conversão hccapx | [R] | 🔲 | |
| Upload para Hashtopolis | [R] | 🔲 | `hashtopolis_upload.py` |

---

## 6. Active Directory / Enterprise

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| AD Recon (LDAP, DC discovery) | [R] | 🔲 | `ad_recon.py` |
| BloodHound Data Collection | [R] | 🔲 | `bloodhound_collector.py` |
| LDAP Enumeration | [R] | 🔲 | |

---

## 7. Bluetooth / BLE

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| BLE Scan (dispositivos próximos) | [M][B][R] | 🔲 | |
| Classic Bluetooth Scan | [R] | 🔲 | `bt_scan_classic.py` |
| BLE Beacon Flood | [R] | 🔲 | `ble_beacon_flood.py` |
| BLE Spam (iOS) | [B][R] | 🔲 | AirDrop, continuity |
| BLE Spam (Windows / Swift Pair) | [M][B][R] | 🔲 | |
| BLE Spam (Samsung) | [M][B][R] | 🔲 | |
| BLE Spam (Android / Google Nearby) | [M][B][R] | 🔲 | |
| BLE Spam (Flipper emulação) | [M] | 🔲 | |
| BLE Spam (todos simultâneos) | [M][B] | 🔲 | |
| Apple AirTag Spoof | [M] | 🔲 | `spoofat` |
| iBeacon Broadcast | [B] | 🔲 | |
| BLE MITM | [R] | 🔲 | `ble_mitm.py` |
| BLE Packet Replay | [R] | 🔲 | `ble_replay.py` |
| BLE DoS | [R] | 🔲 | `bt_dos.py` |
| BLE Pairing Exploitation | [R] | 🔲 | `whisperpair.py` |
| BLE Exfiltração | [R] | 🔲 | `ble_exfil.py` |
| Media Commands (controle mídia) | [B] | 🔲 | play, pause, next |
| Detecção de Skimmers BLE | [M][R] | 🔲 | |
| Bad BLE / DuckyScript via BLE | [B] | 🔲 | |
| Ninebot (Segway) controle BLE | [B] | 🔲 | |

---

## 8. NFC / RFID

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| Leitura de tag NFC/RFID | [B][R] | 🔲 | |
| Leitura 125kHz (Low Frequency) | [B] | 🔲 | |
| Scan de múltiplas tags | [B][R] | 🔲 | |
| Leitura EMV (cartões bancários) | [B][R] | 🔲 | |
| Escrita NDEF | [B][R] | 🔲 | |
| Escrita de dados customizados | [B][R] | 🔲 | |
| Apagar dados de tag | [B][R] | 🔲 | |
| Clonagem de tag | [B][R] | 🔲 | |
| Emulação de tag (Chameleon) | [B] | 🔲 | |
| NFC Bruteforce (chave) | [R] | 🔲 | `nfc_bruteforce.py` |
| NFC Cracking | [R] | 🔲 | `nfc_crack.py` |
| NFC Fuzzing | [R] | 🔲 | `nfc_fuzzer.py` |
| Amiibo (leitura/escrita Nintendo) | [B][R] | 🔲 | |
| Hotel card attacks | [R] | 🔲 | `nfc_hotel.py` |
| Transport card | [R] | 🔲 | `nfc_transport.py` |
| Magic card manipulation | [R] | 🔲 | `nfc_magic.py` |
| SRIX Tool | [B] | 🔲 | |
| PN532 BLE/UART interface | [B] | 🔲 | |
| Gerenciamento de chaves Mifare | [B] | 🔲 | |

---

## 9. IR — Infravermelho

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| TV-B-Gone (desligar TVs) | [B] | 🔲 | universal |
| Leitura / aprendizado de IR | [B] | 🔲 | `IR Read` |
| Envio de IR customizado | [B] | 🔲 | NEC, SIRC, Samsung32, RC5, RC6… |
| IR Jammer | [B] | 🔲 | |
| Controle remoto de TV/AC/Console | [B] | 🔲 | arquivos SD |

---

## 10. RF / SubGHz

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| Scan e cópia de sinal RF | [B] | 🔲 | |
| Gravação RAW de RF | [B] | 🔲 | |
| Replay de sinal RF gravado | [B] | 🔲 | |
| Envio de sinal RF customizado | [B] | 🔲 | |
| Visualização de espectro RF | [B] | 🔲 | |
| Espectrograma (waterfall) | [B] | 🔲 | |
| RF Bruteforce (garagem, portões) | [B] | 🔲 | |
| RF Jammer (full wave) | [B] | 🔲 | |
| RF Jammer Intermitente | [B] | 🔲 | |
| RF Jammer Noise | [B] | 🔲 | |
| RF Jammer Sweep (varredura) | [B] | 🔲 | |

---

## 11. NRF24 (2.4GHz)

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| Espectro 2.4GHz | [B] | 🔲 | |
| RSSI Spectrum 2.4GHz | [B] | 🔲 | |
| MouseJack (ataque mouses/teclados sem fio) | [B] | 🔲 | |
| NRF24 Jammer | [B] | 🔲 | |

---

## 12. FM Radio

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| Broadcast FM (88-108 MHz) | [B] | 🔲 | requer SI4713 |
| Broadcast FM (frequência reservada) | [B] | 🔲 | |
| FM Spectrum Analyzer | [B] | 🔲 | |
| Hijack Traffic Announcements (TA) | [B] | 🔲 | |

---

## 13. SDR (Software Defined Radio)

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| SDR Suite genérico | [R] | 🔲 | `sdr_suite.py` |
| ADS-B (rastreamento de aeronaves) | [R] | 🔲 | `sdr_adsb.py` |
| POCSAG (decodificação de pager) | [R] | 🔲 | `sdr_pocsag.py` |
| Sub-GHz Analysis | [R] | 🔲 | `sdr_subghz.py` |
| Signal Replay via SDR | [R] | 🔲 | `sdr_replay.py` |

---

## 14. GPS

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| Exibição de dados GPS em tempo real | [M][B][R] | 🔲 | lat, lon, alt, precisão |
| Sentenças NMEA (GPS, GLONASS, Galileo…) | [M] | 🔲 | |
| GPS Tracker contínuo | [M][B][R] | 🔲 | |
| Points of Interest (salvar, exportar) | [M] | 🔲 | `gpspoi` |
| Wardriving com GPS | [M][B][R] | 🔲 | |
| Upload Wigle.net | [B][R] | 🔲 | |
| GPS Diagnósticos | [R] | 🔲 | `GPS_Doctor.py` |
| Mobile GPS spoofing | [R] | 🔲 | `mobile_gps.py` |

---

## 15. Exfiltração e C2

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| Reverse Shell (gerador) | [R] | 🔲 | `reverse_shell_gen.py` |
| SSH Reverse Shell | [R] | 🔲 | |
| Discord C2 | [R] | 🔲 | `pagecord.py` |
| Stealth C2 | [R] | 🔲 | `stealthlink.py` |
| HTTP Exfiltration | [R] | 🔲 | |
| DNS Tunneling | [R] | 🔲 | `dns_tunnel.py` |
| ICMP Tunneling | [R] | 🔲 | `icmp_tunnel.py` |
| SMB/FTP/USB Exfiltration | [R] | 🔲 | |
| Dropbox Upload | [R] | 🔲 | |
| Discord Webhook | [R] | 🔲 | |
| Auto Loot Exfil | [R] | 🔲 | `auto_loot_exfil.py` |
| Tailscale VPN | [R] | 🔲 | |
| Port Forwarding | [R] | 🔲 | |
| Proxy Pivot | [R] | 🔲 | |
| Persistence planting | [R] | 🔲 | |

---

## 16. BadUSB / HID

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| BadUSB (scripts DuckyScript) | [B][R] | 🔲 | |
| USB Keyboard virtual | [B][R] | 🔲 | |
| USB Clicker (mouse virtual) | [B] | 🔲 | |
| USB U2F | [B] | 🔲 | |
| USB Mass Storage | [B][R] | 🔲 | |
| HID Injection | [R] | 🔲 | `hid_injector.py` |
| USB Keylogger | [R] | 🔲 | `usb_keylogger.py` |
| BadUSB detector | [R] | 🔲 | |
| USB-Ethernet MITM | [R] | 🔲 | `usb_ethernet_mitm.py` |
| Bad BLE (DuckyScript via BLE) | [B] | 🔲 | |
| Reverse DuckyScript | [R] | 🔲 | `reverse_ducky.py` |

---

## 17. Evasão e Stealth

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| MAC Address Randomization | [M][B][R] | 🔲 | |
| Clone de MAC (AP ou Station) | [M][B] | 🔲 | |
| OS Fingerprint Spoofing | [R] | 🔲 | `fingerprint_spoof.py` |
| Stealth Mode | [R] | 🔲 | |
| Timing Evasion | [R] | 🔲 | |
| Traffic Obfuscation | [R] | 🔲 | |
| Log Sanitization | [R] | 🔲 | `log_cleaner.py` |

---

## 18. LoRa

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| Chat em tempo real via LoRa | [B] | 🔲 | requer módulo LoRa |
| Configuração de frequência LoRa | [B] | 🔲 | |

---

## 19. Ethernet (atacando redes cabeadas)

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| ARP Scan + TCP Port Scan (Ethernet) | [B] | 🔲 | requer W5500 |
| DHCP Starvation (Ethernet) | [B] | 🔲 | |
| MAC Flooding de switch | [B] | 🔲 | |

---

## 20. Scripts / Automação / API JavaScript

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| Interpretador JavaScript embutido | [B] | 🔲 | runtime no ESP32 |
| WiFi API para scripts | [B] | 🔲 | |
| BLE API para scripts | [B] | 🔲 | |
| RF/SubGHz API para scripts | [B] | 🔲 | |
| RFID API para scripts | [B] | 🔲 | |
| IR API para scripts | [B] | 🔲 | |
| BadUSB API para scripts | [B] | 🔲 | |
| GPIO API para scripts | [B] | 🔲 | |
| Payload Scheduler | [R] | 🔲 | `payload_scheduler.py` |
| App Store (install JS apps) | [B] | 🔲 | |

---

## 21. Interface e Sistema

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| Interface LCD (menu navegável) | [M][B][R] | 🔲 | |
| WebUI (controle remoto via browser) | [M][B][R] | 🔲 | |
| WebSocket real-time | [R] | 🔲 | |
| IDE de payloads (editor web) | [R] | 🔲 | |
| Gerenciador de arquivos SD | [M][B][R] | 🔲 | |
| Loot Browser | [R] | 🔲 | `loot_browser.py` |
| Dashboard de Hackstats | [R] | 🔲 | `hackstats_dashboard.py` |
| C2 Dashboard | [R] | 🔲 | `c2_dashboard.py` |
| Notification Center | [R] | 🔲 | `notification_center.py` |
| Controle de brilho de tela | [M][B][R] | 🔲 | |
| Controle de LED/RGB | [M][B] | 🔲 | |
| QR Code generator | [B][R] | 🔲 | |
| QR Code scanner | [R] | 🔲 | |
| PIX (QR Code pagamento BR) | [B] | 🔲 | |
| Relógio / RTC / NTP sync | [B] | 🔲 | |
| Cronômetro / Timer | [B][R] | 🔲 | |
| Mapa + download de tiles | [R] | 🔲 | `map_viewer.py` |
| Rastreamento ISS | [R] | 🔲 | `iss_tracker.py` |
| Calculadora | [B][R] | 🔲 | |
| Gerador de senhas | [R] | 🔲 | `password_generator.py` |
| Conversor Morse | [R] | 🔲 | `morse_code.py` |
| IRC Chat | [R] | 🔲 | `irc_chat.py` |
| Tradutor de idiomas | [R] | 🔲 | `translator.py` |
| Leitor de notícias | [R] | 🔲 | `news_reader.py` |
| Previsão do tempo | [R] | 🔲 | `weather.py` |
| Player de vídeo / Winamp | [R] | 🔲 | |
| Gravador de áudio (microfone) | [B][R] | 🔲 | |
| Espectro de áudio (microfone) | [B][R] | 🔲 | |
| Câmera (captura de imagem) | [R] | 🔲 | |
| Speech-to-Text | [R] | 🔲 | `speech_to_text.py` |
| Object Detection (AI/CV) | [R] | 🔲 | `object_detector.py` |
| BirdNET (detecção de pássaros) | [R] | 🔲 | `birdnet.py` |
| Network Anomaly Detection (ML) | [R] | 🔲 | |
| Jogos (Pac-Man, Snake, Tetris, Doom…) | [B][R] | 🔲 | 31 jogos no Raspyjack |
| ESP-NOW (comunicação entre dispositivos) | [B] | 🔲 | |
| Transferência de arquivos ESP-NOW | [B] | 🔲 | |

---

## 22. Hardware / Sensores

| Recurso | Origem | Status | Observações |
|---------|--------|--------|-------------|
| Monitor de bateria | [M][B][R] | 🔲 | |
| IMU sensor monitoring | [R] | 🔲 | |
| I2C scanner | [B][R] | 🔲 | |
| GPIO Tripwire | [R] | 🔲 | alarme físico |
| Controle de LED | [M][B][R] | 🔲 | |
| Antenna check | [R] | 🔲 | `antenna_check.py` |
| LTE configure | [R] | 🔲 | |
| Serial terminal | [B][R] | 🔲 | |

---

## Resumo por Projeto

| Categoria | Marauder | Bruce | Raspyjack | Total único |
|-----------|:--------:|:-----:|:---------:|:-----------:|
| WiFi Scanning | 15 | 8 | 12 | ~25 |
| WiFi Ataques | 12 | 10 | 10 | ~21 |
| Evil Portal | 5 | 6 | 8 | ~12 |
| Network MITM | 2 | 8 | 20 | ~25 |
| Credenciais/Hash | — | 2 | 10 | ~10 |
| AD/Enterprise | — | — | 3 | 3 |
| Bluetooth/BLE | 8 | 10 | 9 | ~20 |
| NFC/RFID | — | 12 | 14 | ~18 |
| IR | — | 5 | — | 5 |
| RF/SubGHz | — | 11 | — | 11 |
| NRF24 | — | 4 | — | 4 |
| FM Radio | — | 4 | — | 4 |
| SDR | — | — | 5 | 5 |
| GPS | 6 | 4 | 6 | ~10 |
| Exfiltração/C2 | — | 1 | 15 | ~15 |
| BadUSB/HID | — | 5 | 9 | ~11 |
| Evasão/Stealth | 2 | 1 | 7 | ~8 |
| LoRa | — | 2 | — | 2 |
| Ethernet | — | 3 | — | 3 |
| Scripts/Automação | — | 10+ | 5 | ~12 |
| Interface/Sistema | 8 | 12 | 30+ | ~40 |
| Hardware/Sensores | 3 | 4 | 8 | ~10 |
| **TOTAL** | **~61** | **~122** | **~171** | **~283** |

---

*Gerado em: 2026-05-28 — Fontes: ESP32Marauder, Bruce firmware, Raspyjack toolkit*
