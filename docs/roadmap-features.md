# Flint Feature Roadmap — ESP32Marauder · Bruce · Raspyjack

Este documento é a **fonte de verdade** para portar funcionalidades dos três projetos de referência para o Flint.
Serve como base para: criar ferramentas (`tools/`), expandir a HAL (`flint/hal/`), abrir issues no GitHub, escrever skills de contribuição e guiar desenvolvedores.

---

## Como usar este documento

| Objetivo | O que ler |
|----------|-----------|
| Abrir issues no GitHub | Coluna **Descrição**, **Origem → arquivos**, **Label sugerida** |
| Implementar uma tool | Coluna **Flint: onde encaixar**, **Implementação**, **Dependências** |
| Escrever uma skill de porte | Colunas **Implementação** + **Notas técnicas** |
| Guiar um contribuidor | Linha inteira — todas as colunas |

---

## Legenda

| Campo | Valores |
|-------|---------|
| **Origem** | `[M]` ESP32Marauder · `[B]` Bruce · `[R]` Raspyjack |
| **Status** | `🔲 Planejado` · `🔄 Em progresso` · `✅ Implementado` · `⚠️ Parcial` · `❌ Fora de escopo` |
| **Complexidade** | `🟢 Baixa` · `🟡 Média` · `🔴 Alta` |
| **Flint: camada** | `tool` = novo arquivo em `tools/` · `hal` = novo método em `flint/hal/base.py` · `shell` = shell/UI · `both` = tool + HAL |

---

## 1. WiFi — Scanning e Reconhecimento

### 1.1 Scan de Access Points

| Campo | Valor |
|-------|-------|
| **Status** | ✅ Implementado |
| **Origem** | [M][B][R] |
| **Descrição** | Varre todos os canais 2.4GHz (e 5GHz quando suportado) listando SSID, BSSID, canal, RSSI e segurança. Base de quase todos os ataques WiFi. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `scanall()` |
| **Refs — Bruce** | `src/modules/wifi/wifiscan.cpp` |
| **Refs — Raspyjack** | `payloads/reconnaissance/wifi_survey.py` |
| **Flint: onde encaixar** | `tools/wifi/wifi_scan.py` (já existe), `flint/hal/base.py` → `wifi_scan()` (já existe) |
| **Flint: camada** | ✅ já implementado |
| **Notas técnicas** | HAL mock em `flint/hal/mock/wifi.py`. Real em `flint/hal/real/wifi.py`. Requer interface em modo gerenciado. |
| **Label GitHub** | — (já implementado) |
| **Issue GitHub** | — |

---

### 1.2 Scan de Stations/Clientes associados

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [M][B][R] |
| **Descrição** | Lista dispositivos clientes associados a APs próximos — MAC, AP pai, último sinal visto, vendor OUI. Útil como pré-requisito para deauth direcionado. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sniffBeacon()`, estrutura `Station` |
| **Refs — Bruce** | `src/modules/wifi/stations.cpp` |
| **Refs — Raspyjack** | `payloads/reconnaissance/client_hackstats.py` |
| **Flint: onde encaixar** | `tools/wifi/station_scan.py` · HAL: `wifi_station_scan() -> list[dict]` |
| **Flint: camada** | both |
| **Complexidade** | 🟡 Média — requer modo monitor + parser de frames 802.11 |
| **Dependências** | `airmon-ng`, `airodump-ng` (já tem YAML) ou `scapy` |
| **Notas técnicas** | Precisa de interface em monitor mode. Usar `airodump-ng` como ShellTool ou Scapy em worker thread. OUI lookup via arquivo local (ex: `manuf`). |
| **Label GitHub** | `feature`, `wifi`, `recon` |
| **Issue GitHub** | — |

---

### 1.3 Monitoramento de sinal em tempo real (RSSI)

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [M][B] |
| **Descrição** | Exibe gráfico de força de sinal (RSSI) de um AP alvo ao longo do tempo — útil para triangulação física de dispositivos. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sigmon()` |
| **Refs — Bruce** | `src/modules/wifi/sigmon.cpp` |
| **Flint: onde encaixar** | `tools/wifi/sigmon.py` · usa `widgets/line_chart.py` (já existe) |
| **Flint: camada** | tool |
| **Complexidade** | 🟢 Baixa — LineChart widget já pronto |
| **Dependências** | `wifi_scan` HAL, `flint/shell/widgets/line_chart.py` |
| **Notas técnicas** | Poll a cada 1s em worker thread. Renderiza com `LineChart` widget. BSSID alvo selecionado via parâmetro. |
| **Label GitHub** | `feature`, `wifi`, `ui` |
| **Issue GitHub** | — |

---

### 1.4 Captura de Probe Requests

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [M][B][R] |
| **Descrição** | Captura frames Probe Request emitidos por dispositivos próximos buscando redes conhecidas. Revela histórico de redes visitadas. Base para Karma Attack. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sniffProbe()` |
| **Refs — Bruce** | `src/modules/wifi/probescan.cpp` |
| **Refs — Raspyjack** | `payloads/reconnaissance/wifi_probe_dump.py` |
| **Flint: onde encaixar** | `tools/wifi/probe_scan.py` · HAL: `wifi_sniff_probes(iface, callback)` |
| **Flint: camada** | both |
| **Complexidade** | 🟡 Média |
| **Dependências** | Monitor mode, `scapy` ou `airodump-ng` |
| **Notas técnicas** | Usa Scapy `sniff(iface, prn, filter="type mgt subtype probe-req")` em thread. Salva SSID + MAC origem. |
| **Label GitHub** | `feature`, `wifi`, `recon` |
| **Issue GitHub** | — |

---

### 1.5 Captura de Beacon Frames

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [M][B] |
| **Descrição** | Captura e loga todos os beacons 802.11 — útil para inventário passivo sem enviar nenhum frame. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sniffBeacon()` |
| **Refs — Bruce** | `src/modules/wifi/sniffbeacon.cpp` |
| **Flint: onde encaixar** | `tools/wifi/beacon_monitor.py` |
| **Flint: camada** | tool |
| **Complexidade** | 🟢 Baixa |
| **Dependências** | Monitor mode, `scapy` |
| **Label GitHub** | `feature`, `wifi`, `recon` |
| **Issue GitHub** | — |

---

### 1.6 Captura PMKID (WPA/WPA2)

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [M][B][R] |
| **Descrição** | Extrai PMKID do primeiro frame EAPOL sem precisar capturar handshake completo. Permite crack offline (hashcat modo 22000). |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sniffPMKID()` |
| **Refs — Bruce** | `src/modules/wifi/pmkid.cpp` |
| **Refs — Raspyjack** | `payloads/wifi/pmkid_grab.py` |
| **Flint: onde encaixar** | `tools/wifi/pmkid_capture.py` · usa `hcxdumptool` como ShellTool |
| **Flint: camada** | tool (ShellTool) |
| **Complexidade** | 🟡 Média |
| **Dependências** | `hcxdumptool`, `hcxtools`, monitor mode |
| **Notas técnicas** | Output `.pcapng` → conversão com `hcxpcapngtool` → hashcat 22000. Salvar via `storage_set`. |
| **Label GitHub** | `feature`, `wifi`, `attack` |
| **Issue GitHub** | — |

---

### 1.7 Captura de WPA Handshake

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B][R] |
| **Descrição** | Captura o 4-way handshake WPA2 (com ou sem deauth forçado) para crack offline. |
| **Refs — Bruce** | `src/modules/wifi/handshake.cpp` → `captureHandshake()` |
| **Refs — Raspyjack** | `payloads/wifi/handshake_hunter.py`, `payloads/wifi/wifi_handshake_auto.py` |
| **Flint: onde encaixar** | `tools/wifi/handshake_capture.py` · usa `airodump-ng` + `aireplay-ng` |
| **Flint: camada** | tool (ShellTool composto) |
| **Complexidade** | 🟡 Média |
| **Dependências** | `aircrack-ng` suite, monitor mode |
| **Notas técnicas** | Coordena `airodump-ng` (captura) + `aireplay-ng -0` (deauth opcional). Detectar handshake no `.cap`. Salvar em `loot/`. |
| **Label GitHub** | `feature`, `wifi`, `attack` |
| **Issue GitHub** | — |

---

### 1.8 Wardriving (WiFi + GPS)

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [M][B][R] |
| **Descrição** | Varre redes WiFi continuamente enquanto registra coordenadas GPS. Gera arquivo Wigle-compatível para mapeamento. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `wardrive()`, `esp32_marauder/GpsInterface.cpp` |
| **Refs — Bruce** | `src/modules/gps/wardriving.cpp` |
| **Refs — Raspyjack** | `payloads/reconnaissance/WigleStats.py`, `payloads/hardware/gps_live.py` |
| **Flint: onde encaixar** | `tools/wifi/wardriving.py` · HAL: `gps_read() -> dict` |
| **Flint: camada** | both (nova HAL + tool) |
| **Complexidade** | 🔴 Alta — GPS + WiFi scan paralelo + output CSV |
| **Dependências** | `gpsd` ou acesso serial ao GPS, `kismet` (opcional) |
| **Notas técnicas** | GPS via `gpsd-py3` ou leitura serial NMEA em thread separada. Output CSV Wigle: `WigleWifi-1.4` header. |
| **Label GitHub** | `feature`, `wifi`, `gps`, `recon` |
| **Issue GitHub** | — |

---

### 1.9 Port Scan de hosts na rede

| Campo | Valor |
|-------|-------|
| **Status** | ⚠️ Parcial |
| **Origem** | [M][B][R] |
| **Descrição** | Descobre hosts ativos e portas abertas (SSH, HTTP, HTTPS, RDP, Telnet, etc) na rede local. |
| **Refs — Marauder** | `esp32_marauder/CommandLine.cpp` → `portscan` |
| **Refs — Bruce** | `src/modules/wifi/scan_hosts.cpp` |
| **Refs — Raspyjack** | `payloads/reconnaissance/autoNmapScan.py`, `nmap_parser.py` |
| **Flint: onde encaixar** | `tools/net/nmap.py` (já existe YAML), aprimorar com output enriquecido |
| **Flint: camada** | tool |
| **Complexidade** | 🟢 Baixa — ShellTool já estruturado |
| **Dependências** | `nmap` |
| **Notas técnicas** | O YAML `tools/net/nmap.yaml` já existe. Falta rich output screen com tabela de hosts/portas. |
| **Label GitHub** | `enhancement`, `net`, `recon` |
| **Issue GitHub** | — |

---

### 1.10 MAC Tracking (rastreamento de dispositivos)

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [M] |
| **Descrição** | Monitora a presença/ausência de um MAC específico na área, logando timestamps. Útil para surveillance e detecção de intrusão física. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `mactrack()` |
| **Flint: onde encaixar** | `tools/wifi/mac_tracker.py` |
| **Flint: camada** | tool |
| **Complexidade** | 🟢 Baixa |
| **Dependências** | Monitor mode, `scapy` |
| **Label GitHub** | `feature`, `wifi`, `recon` |
| **Issue GitHub** | — |

---

### 1.11 Detecção de Evil Twin / Pineapple

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [M][R] |
| **Descrição** | Detecta APs que clonam SSIDs conhecidos com BSSID diferente (Evil Twin) e equipamentos tipo WiFi Pineapple na área. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sniffPineScan()` |
| **Refs — Raspyjack** | `payloads/wifi/evil_twin.py` (detecção passiva) |
| **Flint: onde encaixar** | `tools/wifi/evil_twin_detect.py` |
| **Flint: camada** | tool |
| **Complexidade** | 🟡 Média |
| **Dependências** | Monitor mode, scan de beacons |
| **Label GitHub** | `feature`, `wifi`, `defense` |
| **Issue GitHub** | — |

---

## 2. WiFi — Ataques

### 2.1 Deauth (genérico e direcionado)

| Campo | Valor |
|-------|-------|
| **Status** | ⚠️ Parcial |
| **Origem** | [M][B][R] |
| **Descrição** | Envia frames de desautenticação 802.11 para desconectar clientes de um AP. Modo genérico (broadcast) ou direcionado (MAC específico). |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `deauth()` |
| **Refs — Bruce** | `src/modules/wifi/deauth.cpp` |
| **Refs — Raspyjack** | `payloads/wifi/deauth.py` |
| **Flint: onde encaixar** | `tools/wifi/wifi_deauth.py` (já existe, verificar completude) · usa `aireplay-ng -0` |
| **Flint: camada** | tool (ShellTool) |
| **Complexidade** | 🟢 Baixa |
| **Dependências** | `aireplay-ng`, monitor mode + injeção |
| **Notas técnicas** | `aireplay-ng -0 <count> -a <BSSID> [-c <client>] <iface>`. Count=0 = contínuo. Avisar o usuário sobre legalidade. |
| **Label GitHub** | `enhancement`, `wifi`, `attack` |
| **Issue GitHub** | — |

---

### 2.2 Beacon Spam

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [M][B][R] |
| **Descrição** | Transmite centenas de beacons falsos criando redes WiFi fantasmas visíveis no scanner. Variantes: lista customizada, SSIDs cômicos, rickroll. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `beacon()`, `funnyBeacon()` · lista de SSIDs em `esp32_marauder/settings.h` |
| **Refs — Bruce** | `src/modules/wifi/beaconspam.cpp` |
| **Refs — Raspyjack** | `payloads/wifi/beacon_flood.py` |
| **Flint: onde encaixar** | `tools/wifi/beacon_spam.py` · usa `scapy` ou `mdk4` |
| **Flint: camada** | tool |
| **Complexidade** | 🟡 Média |
| **Dependências** | `mdk4` (preferível) ou `scapy`, injeção 802.11 |
| **Notas técnicas** | `mdk4 <iface> b -f <ssid_list_file>`. Incluir lista de SSIDs engraçados como preset. Parâmetros: lista de SSIDs, velocidade (pps), canal. |
| **Label GitHub** | `feature`, `wifi`, `attack` |
| **Issue GitHub** | — |

---

### 2.3 Karma Attack

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [M][B][R] |
| **Descrição** | Responde a qualquer Probe Request com um beacon correspondente, fazendo o dispositivo se conectar automaticamente ao AP falso. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `karma()` |
| **Refs — Bruce** | `src/modules/wifi/karma.cpp` |
| **Refs — Raspyjack** | `payloads/wifi/karma_ap.py` |
| **Flint: onde encaixar** | `tools/wifi/karma.py` · usa `hostapd-wpe` ou `bettercap` caplet |
| **Flint: camada** | tool (ShellTool) |
| **Complexidade** | 🔴 Alta — requer AP mode + probe listener simultâneo |
| **Dependências** | `hostapd` ou `bettercap`, modo AP + monitor |
| **Label GitHub** | `feature`, `wifi`, `attack` |
| **Issue GitHub** | — |

---

### 2.4 Evil Twin + Deauth

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B][R] |
| **Descrição** | Clona um AP real (mesmo SSID e BSSID spoofado), executa deauth no AP legítimo e captura conexões dos clientes no AP falso. |
| **Refs — Bruce** | `src/modules/wifi/eviltwin.cpp` → `deauthAndClone()` |
| **Refs — Raspyjack** | `payloads/wifi/evil_twin.py` |
| **Flint: onde encaixar** | `tools/wifi/evil_twin.py` · orquestra `hostapd` + `aireplay-ng` + `dnsmasq` |
| **Flint: camada** | tool |
| **Complexidade** | 🔴 Alta — múltiplos processos, duas interfaces |
| **Dependências** | `hostapd`, `dnsmasq`, `aireplay-ng`, 2x interfaces WiFi |
| **Notas técnicas** | Orquestrar: (1) iface1 monitor → deauth contínuo; (2) iface2 AP → hostapd com SSID clonado; (3) dnsmasq DHCP. |
| **Label GitHub** | `feature`, `wifi`, `attack` |
| **Issue GitHub** | — |

---

### 2.5 WPA Cracking (local)

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B][R] |
| **Descrição** | Executa ataque de dicionário/brute-force em handshake `.cap` ou hash PMKID. |
| **Refs — Raspyjack** | `payloads/wifi/wpa_cracker.py` |
| **Refs — Bruce** | `src/modules/wifi/wpacrack.cpp` |
| **Flint: onde encaixar** | `tools/wifi/wpa_crack.py` · usa `aircrack-ng` ou `hashcat` |
| **Flint: camada** | tool (ShellTool) |
| **Complexidade** | 🟡 Média |
| **Dependências** | `aircrack-ng` ou `hashcat`, wordlist |
| **Notas técnicas** | Input: arquivo `.cap` (de `handshake_capture`) + wordlist. Output: senha ou "not found". Integrar com loot browser. |
| **Label GitHub** | `feature`, `wifi`, `attack` |
| **Issue GitHub** | — |

---

### 2.6 WPS Pixie Dust

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [R] |
| **Descrição** | Explora vulnerabilidade no protocolo WPS para recuperar a senha do AP sem brute-force completo. |
| **Refs — Raspyjack** | `payloads/wifi/wps_pixie.py` |
| **Flint: onde encaixar** | `tools/wifi/wps_attack.py` · usa `reaver` ou `bully` |
| **Flint: camada** | tool (ShellTool) |
| **Complexidade** | 🟡 Média |
| **Dependências** | `reaver` ou `bully`, monitor mode |
| **Label GitHub** | `feature`, `wifi`, `attack` |
| **Issue GitHub** | — |

---

### 2.7 SAE Commit Flood (WPA3 DoS)

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [M] |
| **Descrição** | Inunda o AP com frames SAE Commit forjados, causando DoS em redes WPA3. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sae()` |
| **Flint: onde encaixar** | `tools/wifi/wpa3_dos.py` · usa `scapy` para forjar frames |
| **Flint: camada** | tool |
| **Complexidade** | 🔴 Alta — requer conhecimento de frames SAE |
| **Dependências** | `scapy >= 2.5`, injeção 802.11 |
| **Label GitHub** | `feature`, `wifi`, `attack` |
| **Issue GitHub** | — |

---

## 3. Evil Portal / Captive Portal

### 3.1 Evil Portal com captura de credenciais

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [M][B][R] |
| **Descrição** | Sobe um AP falso com portal cativo que imita páginas de login (operadoras, hotéis, redes corporativas). Captura usuário/senha submetidos. |
| **Refs — Marauder** | `esp32_marauder/EvilPortal.cpp`, templates em SD |
| **Refs — Bruce** | `src/modules/wifi/evil_portal/` · `sd_files/portals/` (templates HTML) |
| **Refs — Raspyjack** | `payloads/wifi/captive_portal.py` · `DNSSpoof/sites/` (86+ templates) · `payloads/wifi/evil_portal/` (84+ templates) |
| **Flint: onde encaixar** | `tools/wifi/evil_portal.py` · usa `hostapd` + `dnsmasq` + servidor HTTP Python embutido |
| **Flint: camada** | tool |
| **Complexidade** | 🔴 Alta |
| **Dependências** | `hostapd`, `dnsmasq`, `iptables`, templates HTML |
| **Notas técnicas** | Fluxo: (1) AP com `hostapd`; (2) DHCP + DNS wildcard com `dnsmasq`; (3) `iptables` redireciona tudo para porta 80; (4) HTTP server serve template; (5) POST de credenciais salvo em `loot/`. Parâmetros: SSID, template, com/sem deauth. |
| **Label GitHub** | `feature`, `wifi`, `attack` |
| **Issue GitHub** | — |

---

### 3.2 DNS Spoof (multi-site)

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [R] |
| **Descrição** | Redireciona consultas DNS de domínios específicos para IPs controlados. 86+ templates de sites fake incluídos. |
| **Refs — Raspyjack** | `DNSSpoof/` · `DNSSpoof/sites/` (templates HTML de Google, Facebook, Netflix…) |
| **Flint: onde encaixar** | `tools/net/dns_spoof.py` · usa `bettercap` caplet ou `dnsspoof` |
| **Flint: camada** | tool (ShellTool) |
| **Complexidade** | 🟡 Média |
| **Dependências** | `bettercap` ou `dnsspoof`, posição MITM prévia |
| **Label GitHub** | `feature`, `net`, `attack` |
| **Issue GitHub** | — |

---

## 4. Network — MITM e Ataques de Rede

### 4.1 ARP MITM

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B][R] |
| **Descrição** | Envenena tabelas ARP de dois hosts (gateway + vítima) para interceptar e retransmitir tráfego (man-in-the-middle clássico). |
| **Refs — Bruce** | `src/modules/network/netcut.cpp` |
| **Refs — Raspyjack** | `payloads/network/arp_mitm.py` |
| **Flint: onde encaixar** | `tools/net/arp_mitm.py` · usa `arpspoof` ou `bettercap` |
| **Flint: camada** | tool (ShellTool) |
| **Complexidade** | 🟡 Média |
| **Dependências** | `arpspoof` (dsniff) ou `bettercap`, `iptables` para forwarding |
| **Notas técnicas** | Ativar IP forwarding: `sysctl net.ipv4.ip_forward=1`. Dupla direção: gateway↔vítima. Desativar no `deinit`. |
| **Label GitHub** | `feature`, `net`, `attack` |
| **Issue GitHub** | — |

---

### 4.2 Responder (LLMNR/NetBIOS/mDNS poisoning)

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B][R] |
| **Descrição** | Responde a consultas LLMNR, NetBIOS-NS e mDNS para capturar hashes NTLMv2 de máquinas Windows. Integração com Responder framework. |
| **Refs — Bruce** | `src/modules/wifi/responder.cpp` |
| **Refs — Raspyjack** | `Responder/` (fork completo), `payloads/network/mdns_poison.py`, `payloads/network/llmnr_query_inject.py` |
| **Flint: onde encaixar** | `tools/net/responder.py` · ShellTool wrapping `Responder.py` |
| **Flint: camada** | tool (ShellTool) |
| **Complexidade** | 🟡 Média |
| **Dependências** | `Responder` (Python), posição na mesma rede |
| **Notas técnicas** | Hashes capturados em `Responder/logs/`. Integrar loot browser para exibir hashes. Parâmetros: interface, módulos ativos. |
| **Label GitHub** | `feature`, `net`, `attack` |
| **Issue GitHub** | — |

---

### 4.3 DHCP Starvation

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B][R] |
| **Descrição** | Exaure o pool DHCP do roteador enviando centenas de requests com MACs falsos, impedindo novos clientes de obter IP. |
| **Refs — Bruce** | `src/modules/ethernet/dhcp_starvation.cpp` |
| **Refs — Raspyjack** | `payloads/network/dhcp_starve.py` |
| **Flint: onde encaixar** | `tools/net/dhcp_starve.py` · usa `yersinia` ou `scapy` |
| **Flint: camada** | tool |
| **Complexidade** | 🟡 Média |
| **Dependências** | `yersinia` ou `scapy` |
| **Label GitHub** | `feature`, `net`, `attack` |
| **Issue GitHub** | — |

---

### 4.4 NTLM Relay

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [R] |
| **Descrição** | Intercepta autenticações NTLM e as retransmite para outros serviços antes que expirem — acesso sem quebrar o hash. |
| **Refs — Raspyjack** | `payloads/credentials/ntlm_relay.py`, `Responder/tools/` |
| **Flint: onde encaixar** | `tools/net/ntlm_relay.py` · usa `impacket ntlmrelayx` |
| **Flint: camada** | tool (ShellTool) |
| **Complexidade** | 🔴 Alta |
| **Dependências** | `impacket`, posição MITM |
| **Label GitHub** | `feature`, `net`, `attack` |
| **Issue GitHub** | — |

---

### 4.5 Packet Sniffer

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [M][B][R] |
| **Descrição** | Captura pacotes em tempo real numa interface, com filtro BPF e exibição no display. Salva PCAP para análise posterior. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sniffRaw()` |
| **Refs — Bruce** | `src/modules/wifi/sniffer.cpp` |
| **Refs — Raspyjack** | `payloads/network/pcap_analyzer.py` |
| **Flint: onde encaixar** | `tools/net/sniffer.py` · usa `tcpdump` como ShellTool |
| **Flint: camada** | tool (ShellTool) |
| **Complexidade** | 🟢 Baixa |
| **Dependências** | `tcpdump`, monitor mode (para WiFi) |
| **Notas técnicas** | ShellTool: `tcpdump -i <iface> -w <loot/pcap>`. Display: contador de pacotes + proto stats. |
| **Label GitHub** | `feature`, `net`, `recon` |
| **Issue GitHub** | — |

---

## 5. Credenciais e Hash

### 5.1 Kerberoasting

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [R] |
| **Descrição** | Solicita tickets Kerberos para SPNs de serviços em domínio AD e extrai hashes TGS para crack offline. |
| **Refs — Raspyjack** | `payloads/credentials/kerberoast.py` |
| **Flint: onde encaixar** | `tools/net/kerberoast.py` · usa `impacket GetUserSPNs` |
| **Flint: camada** | tool (ShellTool) |
| **Complexidade** | 🔴 Alta |
| **Dependências** | `impacket`, acesso ao domínio AD |
| **Label GitHub** | `feature`, `net`, `attack`, `enterprise` |
| **Issue GitHub** | — |

---

### 5.2 AD Recon / LDAP Enum

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [R] |
| **Descrição** | Enumera usuários, grupos, computadores e políticas de um domínio Active Directory via LDAP. Coleta dados para BloodHound. |
| **Refs — Raspyjack** | `payloads/reconnaissance/ad_recon.py`, `payloads/reconnaissance/bloodhound_collector.py` |
| **Flint: onde encaixar** | `tools/net/ad_recon.py` · usa `ldapsearch` ou `impacket` |
| **Flint: camada** | tool |
| **Complexidade** | 🔴 Alta |
| **Dependências** | `ldap-utils` ou `impacket`, credenciais de domínio |
| **Label GitHub** | `feature`, `net`, `recon`, `enterprise` |
| **Issue GitHub** | — |

---

## 6. Bluetooth / BLE

### 6.1 BLE Scan

| Campo | Valor |
|-------|-------|
| **Status** | ⚠️ Parcial |
| **Origem** | [M][B][R] |
| **Descrição** | Descobre dispositivos BLE próximos, exibindo nome, endereço MAC, RSSI e tipo (AirTag, Flipper, etc). |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sniffBt()` |
| **Refs — Bruce** | `src/modules/ble/blescan.cpp` |
| **Refs — Raspyjack** | `payloads/bluetooth/ble_scanner.py` |
| **Flint: onde encaixar** | `tools/ble/bluetoothctl.py` (já existe), enriquecer com detecção de tipo |
| **Flint: camada** | tool |
| **Complexidade** | 🟢 Baixa |
| **Dependências** | `bluetoothctl` ou `hcitool`, `bluez` |
| **Notas técnicas** | Classificar dispositivo por manufacturer data (Apple=AirTag/iPhone, Flipper=UUID específico). |
| **Label GitHub** | `enhancement`, `bluetooth` |
| **Issue GitHub** | — |

---

### 6.2 BLE Spam (multi-plataforma)

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [M][B][R] |
| **Descrição** | Transmite beacons BLE falsos que triggeram notificações/pop-ups em iOS, Android, Windows e Samsung. Variantes por plataforma alvo. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `bleSpam()` · tipos: sourapple, applejuice, swiftpair, samsung, google, flipper |
| **Refs — Bruce** | `src/modules/ble/blespam.cpp` |
| **Refs — Raspyjack** | `payloads/bluetooth/ble_spam.py`, `payloads/bluetooth/ble_beacon_flood.py` |
| **Flint: onde encaixar** | `tools/ble/ble_spam.py` · usa `bluetoothctl` + HCI raw ou `bettercap` BLE |
| **Flint: camada** | tool |
| **Complexidade** | 🟡 Média |
| **Dependências** | `bluez` com HCI raw access (`CAP_NET_RAW`) |
| **Notas técnicas** | Cada perfil usa manufacturer data específico: Apple=`0x004C`, Samsung=`0x0075`, Microsoft Swift Pair=`0x0006`. Usar `hcitool cmd` ou `btlejack`. |
| **Label GitHub** | `feature`, `bluetooth`, `attack` |
| **Issue GitHub** | — |

---

### 6.3 Apple AirTag Spoof

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [M] |
| **Descrição** | Emula um Apple AirTag transmitindo beacons FindMy. Pode ser usado para tracking ou para testar alertas anti-stalking. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `spoofAT()` |
| **Flint: onde encaixar** | `tools/ble/airtag_spoof.py` |
| **Flint: camada** | tool |
| **Complexidade** | 🟡 Média |
| **Dependências** | `bluez`, HCI raw |
| **Label GitHub** | `feature`, `bluetooth` |
| **Issue GitHub** | — |

---

### 6.4 BLE MITM

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [R] |
| **Descrição** | Intercepta comunicação BLE entre dois dispositivos, permitindo leitura e modificação de características GATT. |
| **Refs — Raspyjack** | `payloads/bluetooth/ble_mitm.py` |
| **Flint: onde encaixar** | `tools/ble/ble_mitm.py` · usa `ubertooth` ou `btlejack` |
| **Flint: camada** | tool |
| **Complexidade** | 🔴 Alta |
| **Dependências** | `ubertooth` (hardware) ou `btlejack`, `btmon` |
| **Label GitHub** | `feature`, `bluetooth`, `attack` |
| **Issue GitHub** | — |

---

### 6.5 Detecção de Skimmers BLE

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [M][R] |
| **Descrição** | Identifica leitores de cartão fraudulentos (gas pump skimmers) pela assinatura BLE característica que emitem. |
| **Refs — Marauder** | `esp32_marauder/WiFiScan.cpp` → `sniffSkim()` |
| **Refs — Raspyjack** | `payloads/utils/skimmer_scanner.py` |
| **Flint: onde encaixar** | `tools/ble/skimmer_detect.py` |
| **Flint: camada** | tool |
| **Complexidade** | 🟢 Baixa |
| **Dependências** | `bluetoothctl` |
| **Notas técnicas** | Filtrar por nomes conhecidos de skimmers: `HC-05`, `RNBT-*`, `HC-06`. Comparar manufacturer data. |
| **Label GitHub** | `feature`, `bluetooth`, `defense` |
| **Issue GitHub** | — |

---

## 7. NFC / RFID

### 7.1 Leitura de tag NFC

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B][R] |
| **Descrição** | Lê qualquer tag NFC (NDEF, Mifare Classic, Ultralight, DESFire, EMV) e exibe tipo, UID e dados. |
| **Refs — Bruce** | `src/modules/rfid/nfcread.cpp` · módulos: PN532, RC522, ST25R3916 |
| **Refs — Raspyjack** | `payloads/nfc_rfid/nfc_reader.py`, `payloads/nfc_rfid/_nfc_driver.py` |
| **Flint: onde encaixar** | `tools/nfc/nfc_read.py` · HAL: `nfc_read() -> dict` |
| **Flint: camada** | both (nova categoria `tools/nfc/`, novos métodos HAL) |
| **Complexidade** | 🟡 Média |
| **Dependências** | `libnfc`, `nfcpy` (Python), hardware NFC (ACR122U, PN532 USB) |
| **Notas técnicas** | Criar `flint/hal/base.py` → `nfc_read()`, `nfc_write(data)`, `nfc_emulate(uid)`. Mock retorna tag fake. |
| **Label GitHub** | `feature`, `nfc`, `new-hal` |
| **Issue GitHub** | — |

---

### 7.2 Clonagem de tag NFC

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B][R] |
| **Descrição** | Lê uma tag NFC e grava todos os dados em outra tag compatível (clone). Suporta Mifare Classic com ataque de chave. |
| **Refs — Bruce** | `src/modules/rfid/clone.cpp` |
| **Refs — Raspyjack** | `payloads/nfc_rfid/nfc_cloner.py`, `payloads/nfc_rfid/nfc_crack.py` |
| **Flint: onde encaixar** | `tools/nfc/nfc_clone.py` |
| **Flint: camada** | tool |
| **Complexidade** | 🔴 Alta — Mifare requer crack de chave |
| **Dependências** | `libnfc`, `mfoc` (Mifare offline crack), `nfcpy` |
| **Label GitHub** | `feature`, `nfc`, `attack` |
| **Issue GitHub** | — |

---

### 7.3 Leitura EMV (cartões bancários)

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B][R] |
| **Descrição** | Lê dados públicos de cartões bancários NFC: PAN (número), validade, histórico de transações. |
| **Refs — Bruce** | `src/modules/rfid/emv.cpp` |
| **Refs — Raspyjack** | `payloads/nfc_rfid/nfc_emv.py` |
| **Flint: onde encaixar** | `tools/nfc/emv_read.py` · usa `nfcpy` + `emv-utils` |
| **Flint: camada** | tool |
| **Complexidade** | 🟡 Média |
| **Dependências** | `nfcpy`, `emv-utils` |
| **Label GitHub** | `feature`, `nfc` |
| **Issue GitHub** | — |

---

## 8. IR — Infravermelho

### 8.1 TV-B-Gone (apagar TVs)

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B] |
| **Descrição** | Transmite sequencialmente códigos de desligamento de centenas de modelos de TV, monitor e projetor. |
| **Refs — Bruce** | `src/modules/ir/tvbgone.cpp` · base de dados de códigos em `sd_files/infrared/` |
| **Flint: onde encaixar** | `tools/ir/tvbgone.py` · HAL: `ir_send()` (já existe) |
| **Flint: camada** | tool |
| **Complexidade** | 🟢 Baixa |
| **Dependências** | Hardware IR TX (`lirc` ou GPIO direto), `flint/hal/base.py` → `ir_send()` (já existe) |
| **Notas técnicas** | Banco de dados de sinais em formato `.ir` (Flipper) ou LIRC `.conf`. Converter e incluir em `tools/ir/data/`. |
| **Label GitHub** | `feature`, `ir` |
| **Issue GitHub** | — |

---

### 8.2 IR Learn (aprender comandos)

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B] |
| **Descrição** | Recebe e decodifica um sinal IR, identificando protocolo (NEC, SIRC, RC5, Samsung32, etc) e gravando para replay. |
| **Refs — Bruce** | `src/modules/ir/irread.cpp` · protocolos suportados: NEC, NECext, SIRC, SIRC15, SIRC20, Samsung32, RC5, RC5X, RC6 |
| **Flint: onde encaixar** | `tools/ir/ir_learn.py` · HAL: `ir_receive()` (já existe) |
| **Flint: camada** | tool |
| **Complexidade** | 🟢 Baixa |
| **Dependências** | Hardware IR RX, `flint/hal/base.py` → `ir_receive()` (já existe) |
| **Label GitHub** | `feature`, `ir` |
| **Issue GitHub** | — |

---

### 8.3 IR Replay

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B] |
| **Descrição** | Retransmite um sinal IR previamente gravado. Útil para controlar dispositivos sem o controle original. |
| **Refs — Bruce** | `src/modules/ir/customir.cpp` · arquivos `.ir` em SD |
| **Flint: onde encaixar** | `tools/ir/ir_replay.py` · usa arquivos da pasta `loot/ir/` |
| **Flint: camada** | tool |
| **Complexidade** | 🟢 Baixa |
| **Dependências** | `ir_send()` HAL, `storage_get()` |
| **Label GitHub** | `feature`, `ir` |
| **Issue GitHub** | — |

---

## 9. RF / SubGHz

> **Nota de hardware:** Todos os recursos RF requerem hardware dedicado (CC1101 ou similar). No Raspberry Pi pode ser coberto por SDR (RTL-SDR) para recepção e HackRF/YardStick One para transmissão.

### 9.1 RF Scan e Cópia

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B] |
| **Descrição** | Escaneia uma frequência SubGHz, detecta transmissões e copia o sinal raw para replay. |
| **Refs — Bruce** | `src/modules/rf/rfscan.cpp`, `src/modules/rf/rfrecord.cpp` |
| **Flint: onde encaixar** | `tools/rf/rf_scan.py` · HAL: `rf_scan(freq) -> bytes`, `rf_transmit(data, freq)` |
| **Flint: camada** | both (nova categoria `tools/rf/`, novos métodos HAL) |
| **Complexidade** | 🔴 Alta |
| **Dependências** | SDR (RTL-SDR + `rtl_433`) para RX; YardStick One para TX |
| **Notas técnicas** | `rtl_433 -f <freq> -F json` como ShellTool para RX. TX via `rfcat` (YardStick) ou `hackrf_transfer`. |
| **Label GitHub** | `feature`, `rf`, `new-hal` |
| **Issue GitHub** | — |

---

### 9.2 RF Bruteforce (garagens/portões)

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B] |
| **Descrição** | Testa sistematicamente todos os códigos possíveis para sistemas de garagem fixos (código fixo, não rolling code). |
| **Refs — Bruce** | `src/modules/rf/rfbrute.cpp` |
| **Refs — Raspyjack** | `payloads/scripts/rf_brute.js` (versão JavaScript para Bruce) |
| **Flint: onde encaixar** | `tools/rf/rf_brute.py` |
| **Flint: camada** | tool |
| **Complexidade** | 🔴 Alta |
| **Dependências** | Hardware TX SubGHz |
| **Label GitHub** | `feature`, `rf`, `attack` |
| **Issue GitHub** | — |

---

## 10. GPS

### 10.1 GPS Tracker em tempo real

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [M][B][R] |
| **Descrição** | Exibe coordenadas GPS (lat, lon, alt, precisão, satélites) em tempo real. Loga trilha com timestamp. |
| **Refs — Marauder** | `esp32_marauder/GpsInterface.cpp` · tipos NMEA: GPS, GLONASS, Galileo, NavIC, QZSS, BeiDou |
| **Refs — Bruce** | `src/modules/gps/gpstracker.cpp` |
| **Refs — Raspyjack** | `payloads/hardware/gps_live.py`, `payloads/hardware/gps_tracker.py` |
| **Flint: onde encaixar** | `tools/system/gps_tracker.py` · HAL: `gps_read() -> dict` |
| **Flint: camada** | both |
| **Complexidade** | 🟡 Média |
| **Dependências** | `gpsd` ou acesso serial `/dev/ttyAMA0`, `gpsd-py3` |
| **Notas técnicas** | Mock retorna coordenadas fixas (lat=-23.5, lon=-46.6, "São Paulo"). Real lê `gpsd` via socket ou NMEA serial. |
| **Label GitHub** | `feature`, `gps`, `new-hal` |
| **Issue GitHub** | — |

---

### 10.2 Upload Wigle.net

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B][R] |
| **Descrição** | Envia arquivo CSV de wardriving para a base de dados pública Wigle.net via API. |
| **Refs — Bruce** | `src/modules/gps/wigle.cpp` |
| **Refs — Raspyjack** | `payloads/reconnaissance/WigleStats.py` |
| **Flint: onde encaixar** | `tools/wifi/wigle_upload.py` · usa `requests` contra API Wigle |
| **Flint: camada** | tool |
| **Complexidade** | 🟢 Baixa |
| **Dependências** | Conexão à internet, conta Wigle, `requests` |
| **Label GitHub** | `feature`, `wifi`, `gps` |
| **Issue GitHub** | — |

---

## 11. Exfiltração e C2

### 11.1 DNS Tunneling

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [R] |
| **Descrição** | Exfiltra dados codificando-os em consultas DNS para contornar firewalls que bloqueiam TCP/UDP mas permitem DNS. |
| **Refs — Raspyjack** | `payloads/exfiltration/dns_tunnel.py` |
| **Flint: onde encaixar** | `tools/net/dns_tunnel.py` · usa `iodine` ou `dnscat2` |
| **Flint: camada** | tool (ShellTool) |
| **Complexidade** | 🔴 Alta |
| **Dependências** | `iodine` ou `dnscat2`, controle de domínio externo |
| **Label GitHub** | `feature`, `net`, `exfil` |
| **Issue GitHub** | — |

---

### 11.2 Reverse Shell Generator

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [R] |
| **Descrição** | Gera comandos de reverse shell para diversas linguagens/plataformas (bash, python, php, nc, powershell). Exibe como QR code para facilitar implantação. |
| **Refs — Raspyjack** | `payloads/remote_access/reverse_shell_gen.py` |
| **Flint: onde encaixar** | `tools/system/revshell_gen.py` |
| **Flint: camada** | tool |
| **Complexidade** | 🟢 Baixa |
| **Dependências** | Nenhuma (geração local) |
| **Label GitHub** | `feature`, `utils` |
| **Issue GitHub** | — |

---

## 12. BadUSB / HID

### 12.1 BadUSB (DuckyScript)

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B][R] |
| **Descrição** | Executa scripts DuckyScript emulando um teclado USB, injetando teclas automaticamente na máquina alvo. |
| **Refs — Bruce** | `src/modules/others/badusb.cpp` · scripts em `sd_files/BadUSB and BlueDucky/` |
| **Refs — Raspyjack** | `payloads/usb/hid_injector.py`, `payloads/usb/ducky_library.py` |
| **Flint: onde encaixar** | `tools/system/badusb.py` · HAL: `hid_inject(script: str)` |
| **Flint: camada** | both |
| **Complexidade** | 🟡 Média |
| **Dependências** | `usb-gadget` kernel module, Raspberry Pi com OTG |
| **Notas técnicas** | Requer Pi em modo USB gadget (configfs). Parser DuckyScript: `STRING`, `DELAY`, `ENTER`, `GUI`, etc. |
| **Label GitHub** | `feature`, `hid`, `new-hal` |
| **Issue GitHub** | — |

---

## 13. Evasão e Stealth

### 13.1 MAC Randomization

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [M][B][R] |
| **Descrição** | Altera o endereço MAC da interface WiFi/Ethernet para um valor aleatório ou pré-definido. |
| **Refs — Marauder** | `esp32_marauder/CommandLine.cpp` → `randapmac`, `randstamac`, `cloneapmac` |
| **Refs — Bruce** | `src/modules/wifi/changemac.cpp` |
| **Refs — Raspyjack** | `payloads/evasion/mac_randomizer.py` |
| **Flint: onde encaixar** | `tools/net/mac_changer.py` · usa `macchanger` como ShellTool |
| **Flint: camada** | tool (ShellTool) |
| **Complexidade** | 🟢 Baixa |
| **Dependências** | `macchanger` |
| **Notas técnicas** | `macchanger -r <iface>` (aleatório) ou `macchanger -m <mac> <iface>` (específico). Restaurar no `deinit`. |
| **Label GitHub** | `feature`, `net`, `evasion` |
| **Issue GitHub** | — |

---

## 14. SDR (Software Defined Radio)

### 14.1 ADS-B (rastreamento de aeronaves)

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [R] |
| **Descrição** | Recebe e decodifica transponders ADS-B de aeronaves (1090MHz), exibindo matrícula, altitude, velocidade e posição. |
| **Refs — Raspyjack** | `payloads/sdr/sdr_adsb.py` |
| **Flint: onde encaixar** | `tools/rf/adsb.py` · usa `dump1090-fa` como ShellTool |
| **Flint: camada** | tool (ShellTool) |
| **Complexidade** | 🟡 Média |
| **Dependências** | RTL-SDR hardware, `dump1090-fa` ou `rtl_adsb` |
| **Label GitHub** | `feature`, `rf`, `sdr` |
| **Issue GitHub** | — |

---

### 14.2 POCSAG Pager Decoder

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [R] |
| **Descrição** | Decodifica mensagens de pager no protocolo POCSAG (~152/462 MHz). Frequentemente sem criptografia. |
| **Refs — Raspyjack** | `payloads/sdr/sdr_pocsag.py` |
| **Flint: onde encaixar** | `tools/rf/pocsag.py` · usa `rtl_fm` + `multimon-ng` |
| **Flint: camada** | tool |
| **Complexidade** | 🟡 Média |
| **Dependências** | RTL-SDR, `multimon-ng`, `rtl-sdr` tools |
| **Label GitHub** | `feature`, `rf`, `sdr` |
| **Issue GitHub** | — |

---

## 15. Interface e Utilidades

### 15.1 WebUI / Screen Cast

| Campo | Valor |
|-------|-------|
| **Status** | ⚠️ Parcial |
| **Origem** | [M][B][R] |
| **Descrição** | Serve a tela do Flint via HTTP/WebSocket para controle remoto em qualquer browser. |
| **Refs — Raspyjack** | `web_server.py`, `device_server.py`, `web/` |
| **Refs — Bruce** | `src/core/webui.cpp` |
| **Flint: onde encaixar** | `flint/web/server.py` (já existe), `flint/web/screen_cast.py` (já existe) — aprimorar UI |
| **Flint: camada** | shell |
| **Complexidade** | 🟡 Média |
| **Label GitHub** | `enhancement`, `ui` |
| **Issue GitHub** | — |

---

### 15.2 Loot Browser

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [R] |
| **Descrição** | Browser de arquivos capturados (handshakes, credenciais, PCAPs, NFC dumps) com visualização e export. |
| **Refs — Raspyjack** | `payloads/utils/loot_browser.py`, WebUI `/api/loot/list`, `/api/loot/view` |
| **Flint: onde encaixar** | `tools/system/loot_browser.py` |
| **Flint: camada** | tool |
| **Complexidade** | 🟡 Média |
| **Dependências** | `storage_get/set` HAL, navegação por arquivos |
| **Notas técnicas** | Usar UP/DOWN para navegar lista, OK para visualizar, KEY1 para deletar. Loot path: `~/.local/share/flint/loot/`. |
| **Label GitHub** | `feature`, `utils` |
| **Issue GitHub** | — |

---

### 15.3 QR Code Generator

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B][R] |
| **Descrição** | Gera e exibe QR codes no display para qualquer texto (URL, credenciais, payloads, PIX). |
| **Refs — Bruce** | `src/modules/others/qrcode.cpp` · suporte a PIX |
| **Refs — Raspyjack** | `payloads/utils/qr_generator.py` |
| **Flint: onde encaixar** | `tools/system/qr_gen.py` · usa `qrcode` Python lib |
| **Flint: camada** | tool |
| **Complexidade** | 🟢 Baixa |
| **Dependências** | `qrcode[pil]` Python package |
| **Notas técnicas** | Renderizar QR diretamente no PIL Image. Input via teclado virtual ou parâmetro. |
| **Label GitHub** | `feature`, `utils` |
| **Issue GitHub** | — |

---

### 15.4 HAL: GPS

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [M][B][R] |
| **Descrição** | Novos métodos HAL para GPS — necessários para wardriving, tracker e POI. |
| **Flint: onde encaixar** | `flint/hal/base.py` + `flint/hal/mock/gps.py` + `flint/hal/real/gps.py` |
| **Flint: camada** | hal |
| **Complexidade** | 🟡 Média |
| **Notas técnicas** | Métodos a adicionar: `gps_read() -> dict` (lat, lon, alt, speed, hdop, sats), `gps_is_fixed() -> bool`. Mock: coordenadas fixas. Real: `gpsd-py3`. |
| **Label GitHub** | `feature`, `hal`, `gps` |
| **Issue GitHub** | — |

---

### 15.5 HAL: NFC

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B][R] |
| **Descrição** | Novos métodos HAL para NFC — abstrai `libnfc`/`nfcpy` do resto do código. |
| **Flint: onde encaixar** | `flint/hal/base.py` + `flint/hal/mock/nfc.py` + `flint/hal/real/nfc.py` |
| **Flint: camada** | hal |
| **Complexidade** | 🟡 Média |
| **Notas técnicas** | Métodos: `nfc_read() -> dict`, `nfc_write(data: bytes) -> bool`, `nfc_poll() -> dict | None`. Mock retorna tag Mifare fake. Real usa `nfcpy`. |
| **Label GitHub** | `feature`, `hal`, `nfc` |
| **Issue GitHub** | — |

---

### 15.6 HAL: RF (SubGHz)

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B] |
| **Descrição** | Novos métodos HAL para transmissão/recepção RF SubGHz — abstrai CC1101, RTL-SDR, HackRF. |
| **Flint: onde encaixar** | `flint/hal/base.py` + `flint/hal/mock/rf.py` + `flint/hal/real/rf.py` |
| **Flint: camada** | hal |
| **Complexidade** | 🔴 Alta |
| **Notas técnicas** | Métodos: `rf_receive(freq_mhz, duration) -> bytes`, `rf_transmit(data, freq_mhz)`. Real: RTL-SDR via `pyrtlsdr` (RX) + YardStick/HackRF (TX). |
| **Label GitHub** | `feature`, `hal`, `rf` |
| **Issue GitHub** | — |

---

### 15.7 HAL: HID / BadUSB

| Campo | Valor |
|-------|-------|
| **Status** | 🔲 Planejado |
| **Origem** | [B][R] |
| **Descrição** | Novo método HAL para injeção HID — abstrai USB gadget do Raspberry Pi. |
| **Flint: onde encaixar** | `flint/hal/base.py` + `flint/hal/mock/hid.py` + `flint/hal/real/hid.py` |
| **Flint: camada** | hal |
| **Complexidade** | 🟡 Média |
| **Notas técnicas** | Método: `hid_inject(script: str, layout: str = "us")`. Real: escreve em `/dev/hidg0` via USB gadget configfs. Mock: loga keystrokes. |
| **Label GitHub** | `feature`, `hal`, `hid` |
| **Issue GitHub** | — |

---

## 16. Novas Categorias de Tools Necessárias

| Categoria | Diretório | Tools planejadas | Label GitHub |
|-----------|-----------|-----------------|--------------|
| IR | `tools/ir/` | `tvbgone`, `ir_learn`, `ir_replay`, `ir_jammer` | `new-category`, `ir` |
| NFC | `tools/nfc/` | `nfc_read`, `nfc_clone`, `emv_read`, `nfc_brute` | `new-category`, `nfc` |
| RF | `tools/rf/` | `rf_scan`, `rf_brute`, `adsb`, `pocsag`, `rf_jam` | `new-category`, `rf` |
| GPS | integrado em `tools/wifi/` e `tools/system/` | `gps_tracker`, `wardriving`, `wigle_upload` | `gps` |

---

## Resumo de Prioridades

### Alta Prioridade (base para outros recursos)

| # | Recurso | Complexidade | Dependência de outros |
|---|---------|:------------:|:---------------------:|
| 1 | HAL: GPS | 🟡 | Wardriving, Tracker |
| 2 | HAL: NFC | 🟡 | Todos os tools NFC |
| 3 | HAL: HID | 🟡 | BadUSB |
| 4 | WPA Handshake Capture | 🟡 | WPA Crack |
| 5 | ARP MITM | 🟡 | DNS Spoof, Responder, Evil Portal |
| 6 | Evil Portal | 🔴 | — |
| 7 | BLE Spam | 🟡 | — |
| 8 | MAC Changer | 🟢 | Evasão geral |

### Baixa Complexidade (bons para contribuidores iniciantes)

| # | Recurso | Arquivo alvo |
|---|---------|-------------|
| 1 | MAC Changer | `tools/net/mac_changer.py` |
| 2 | QR Code Generator | `tools/system/qr_gen.py` |
| 3 | TV-B-Gone | `tools/ir/tvbgone.py` |
| 4 | Signal Monitor (RSSI) | `tools/wifi/sigmon.py` |
| 5 | Beacon Monitor passivo | `tools/wifi/beacon_monitor.py` |
| 6 | Skimmer Detect | `tools/ble/skimmer_detect.py` |
| 7 | Loot Browser | `tools/system/loot_browser.py` |
| 8 | Reverse Shell Generator | `tools/system/revshell_gen.py` |

---

## Guia Rápido para Contribuidores

### Implementar uma tool simples (ShellTool)

```
1. Copiar tools/net/ping.py como base
2. Criar tools/<categoria>/<tool_id>.py com @flint_tool
3. Rodar: python tools/scripts/gen_yaml.py <binário> > tools/<categoria>/<tool_id>.yaml
4. Editar o YAML: ajustar params, descriptions, args_order
5. Adicionar categoria em flint/shell/categories.py se necessária
6. Rodar: make test  (FLINT_MOCK_HAL=1 pytest)
```

### Implementar uma tool com novo HAL

```
1. Adicionar método abstrato em flint/hal/base.py
2. Implementar mock em flint/hal/mock/<módulo>.py (dados realistas)
3. Implementar real em flint/hal/real/<módulo>.py
4. Criar tool em tools/<categoria>/<tool_id>.py
5. make test para validar contrato
```

### Padrão de thread para operações lentas

```python
# init() deve retornar em < 16ms — toda I/O em thread separada
def init(self, ctx):
    self._running = True
    threading.Thread(target=self._worker, daemon=True).start()

def deinit(self, ctx):
    self._running = False  # worker verifica este flag

def _worker(self):
    while self._running:
        data = self._ctx.hal.alguma_operacao()
        self._resultado = data
        time.sleep(1.0)
```

---

*Gerado em: 2026-05-28 — Fontes: ESP32Marauder · Bruce · Raspyjack · flint-py codebase*
