"""CompositeHAL — single delegation layer for all FlintHAL abstract methods.

Each sub-HAL handles one hardware domain; this class wires them into the
FlintHAL contract once, eliminating the duplication in factory.py.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from flint.hal.base import FlintHAL

if TYPE_CHECKING:
    from flint.hal.capabilities import DeviceCapabilities
    from flint.hal.ports import (
        WifiPort, BtPort, IrPort, SoundPort, StoragePort, SysPort,
        HidPort, RfPort, NfcPort, LoraPort, Nrf24Port,
    )


class CompositeHAL(FlintHAL):
    def __init__(
        self,
        *,
        wifi: "WifiPort",
        bt: "BtPort",
        ir: "IrPort",
        sound: "SoundPort",
        storage: "StoragePort",
        sys: "SysPort",
        hid: "HidPort",
        rf: "RfPort",
        nfc: "NfcPort",
        lora: "LoraPort",
        nrf24: "Nrf24Port",
        caps: "DeviceCapabilities",
    ) -> None:
        self._wifi    = wifi
        self._bt      = bt
        self._ir      = ir
        self._sound   = sound
        self._storage = storage
        self._sys     = sys
        self._hid     = hid
        self._rf      = rf
        self._nfc     = nfc
        self._lora    = lora
        self._nrf24   = nrf24
        self._caps    = caps

    # Wi-Fi
    def wifi_scan(self):                                                   return self._wifi.scan()
    def wifi_connect(self, ssid, password):                                return self._wifi.connect(ssid, password)
    def wifi_disconnect(self):                                             return self._wifi.disconnect()
    def wifi_enable(self):                                                 return self._wifi.enable()
    def wifi_disable(self):                                                return self._wifi.disable()
    def wifi_status(self) -> dict:                                         return self._wifi.status()
    def wifi_monitor_mode(self, interface):                                return self._wifi.monitor_mode(interface)
    def wifi_disable_monitor_mode(self, interface):                        return self._wifi.disable_monitor_mode(interface)
    def wifi_ap_up(self, interface, gateway_cidr):                         return self._wifi.ap_up(interface, gateway_cidr)
    def wifi_ap_down(self, interface):                                     return self._wifi.ap_down(interface)
    def wifi_nat_up(self, interface):                                      return self._wifi.nat_up(interface)
    def wifi_nat_down(self):                                               return self._wifi.nat_down()
    def wifi_sniff_probes(self, interface, callback, stop_flag):           return self._wifi.sniff_probes(interface, callback, stop_flag)
    def wifi_sniff_packets(self, interface, on_tick, stop_flag):           return self._wifi.sniff_packets(interface, on_tick, stop_flag)
    def wifi_sniff_beacons(self, interface, on_beacon, stop_flag, timeout=None):
        return self._wifi.sniff_beacons(interface, on_beacon, stop_flag, timeout)
    def wifi_beacon_capture_session(self, interface, on_beacon, stop_flag):
        return self._wifi.beacon_capture_session(interface, on_beacon, stop_flag)
    def wifi_sniff_eapol(self, interface, on_frame, stop_flag):            return self._wifi.sniff_eapol(interface, on_frame, stop_flag)
    def wifi_inject_eapol_msg1(self, interface, bssid, client_mac, channel): return self._wifi.inject_eapol_msg1(interface, bssid, client_mac, channel)
    def wifi_sniff_pwnagotchi(self, interface, on_peer, stop_flag):        return self._wifi.sniff_pwnagotchi(interface, on_peer, stop_flag)
    def wifi_monitor_iface(self):                                            return self._wifi.monitor_iface()
    def wifi_is_usb_dongle_iface(self, interface):                           return self._wifi.is_usb_dongle_iface(interface)
    def wifi_interfaces(self):                                               return self._wifi.interfaces()
    def wifi_nexmon_fw_active(self):                                         return self._wifi.nexmon_fw_active()
    def wifi_nexmon_activation_pending_reboot(self):                         return self._wifi.nexmon_activation_pending_reboot()
    def wifi_nexmon_activate_firmware(self):                                 return self._wifi.nexmon_activate_firmware()
    def wifi_nexmon_restore_firmware(self):                                  return self._wifi.nexmon_restore_firmware()
    def wifi_nexmon_active(self):                                            return self._wifi.nexmon_active()
    def wifi_nexmon_swap(self, enable):                                      return self._wifi.nexmon_swap(enable)
    def wifi_nexmon_last_rssi_mac(self):                                     return self._wifi.nexmon_last_rssi_mac()
    def wifi_nexmon_set_channel(self, channel):                             return self._wifi.nexmon_set_channel(channel)

    # Bluetooth
    def bt_scan(self):                                                     return self._bt.scan()
    def bt_advertise(self, name):                                          return self._bt.advertise(name)
    def bt_stop_advertise(self):                                           return self._bt.stop_advertise()
    def bt_findmy_advertise(self, payload, mac, interval_ms=2000):         return self._bt.findmy_advertise(payload, mac, interval_ms)
    def bt_findmy_stop(self):                                              return self._bt.findmy_stop()
    def bt_ble_adv_once(self, adv_bytes, connectable=False):               return self._bt.adv_once(adv_bytes, connectable)

    # IR
    def ir_send(self, pattern, freq_hz=38000, duty_cycle=None):            return self._ir.send(pattern, freq_hz, duty_cycle)
    def ir_receive(self, timeout):                                         return self._ir.receive(timeout)

    # Sound
    def sound_beep(self, freq_hz=880, duration_ms=300):                     return self._sound.beep(freq_hz, duration_ms)
    def sound_notify(self):                                                 return self._sound.notify()
    def sound_pulse(self, next_pulse, duration_ms, stop_flag):             return self._sound.pulse(next_pulse, duration_ms, stop_flag)

    # Storage
    def storage_get(self, ctx, tool_id, key):                              return self._storage.get(ctx, tool_id, key)
    def storage_set(self, ctx, tool_id, key, value):                       return self._storage.set(ctx, tool_id, key, value)
    def storage_delete(self, ctx, tool_id, key):                           return self._storage.delete(ctx, tool_id, key)

    # HID
    def hid_inject(self, script, layout="us"):                             return self._hid.inject(script, layout)
    def hid_configure_gadget(self, manufacturer, product, vid, pid):       return self._hid.configure_gadget(manufacturer, product, vid, pid)
    def hid_bind_gadget(self):                                            return self._hid.bind_gadget()
    def hid_unbind_gadget(self):                                          return self._hid.unbind_gadget()

    # System
    def sys_exec(self, argv):                                              return self._sys.exec(argv)
    def sys_spawn(self, argv, on_line, stop_flag):                         return self._sys.spawn(argv, on_line, stop_flag)
    def sys_memory_mb(self):                                               return self._sys.memory_mb()
    def sys_mem_total_mb(self):                                            return self._sys.mem_total_mb()
    def sys_cpu_percent(self):                                             return self._sys.cpu_percent()
    def sys_net_interfaces(self):                                          return self._sys.net_interfaces()
    def sys_temp_celsius(self):                                            return self._sys.temp_celsius()
    def sys_disk_gb(self):                                                 return self._sys.disk_gb()
    def sys_uptime_seconds(self):                                          return self._sys.uptime_seconds()
    def sys_load_avg(self):                                                return self._sys.load_avg()
    def sys_net_rates(self):                                               return self._sys.net_rates()
    def sys_iface_ips(self):                                               return self._sys.iface_ips()
    def sys_battery_percent(self):                                         return self._sys.battery_percent()
    def sys_battery_voltage_mv(self):                                      return self._sys.battery_voltage_mv()
    def sys_battery_charging(self):                                        return self._sys.battery_charging()
    def sys_sd_disk_gb(self):                                              return self._sys.sd_disk_gb()
    def sys_backlight(self, level):                                        return self._sys.backlight(level)
    def sys_reboot(self):                                                  return self._sys.reboot()

    # Capabilities — injected by assembly, no inline if-sprawl
    def capabilities(self) -> "DeviceCapabilities":                        return self._caps

    # RF / SubGHz
    def rf_capabilities(self):                                             return self._rf.capabilities()
    def rf_scan_freq(self, freq_mhz, timeout_s=5.0):                      return self._rf.scan_freq(freq_mhz, timeout_s)
    def rf_rssi_at(self, freq_mhz):                                        return self._rf.rssi_at(freq_mhz)
    def rf_receive(self, freq_mhz, timeout_s=10.0, preset="ook"):          return self._rf.receive(freq_mhz, timeout_s, preset)
    def rf_transmit(self, signal, freq_mhz):                               return self._rf.transmit(signal, freq_mhz)
    def rf_record(self, freq_mhz, stop, on_pulses, max_s=60.0, preset="ook"): return self._rf.record(freq_mhz, stop, on_pulses, max_s, preset)

    # NFC
    def nfc_capabilities(self):                                            return self._nfc.capabilities()
    def nfc_scan(self, timeout_s=3.0, on_detected=None):                   return self._nfc.scan(timeout_s, on_detected)
    def nfc_apdu_select(self, timeout_s=5.0):                              return self._nfc.apdu_select(timeout_s)
    def nfc_apdu_transceive(self, apdu, timeout_s=3.0):                    return self._nfc.apdu_transceive(apdu, timeout_s)
    def nfc_apdu_close(self):                                              return self._nfc.apdu_close()
    def nfc_write_ndef(self, message, timeout_s=5.0, on_progress=None, stop=None): return self._nfc.write_ndef(message, timeout_s, on_progress, stop)
    def nfc_mifare_classic_auth(self, block, key, key_type, timeout_s=3.0): return self._nfc.mifare_classic_auth(block, key, key_type, timeout_s)
    def nfc_mifare_classic_read_block(self, block):                        return self._nfc.mifare_classic_read_block(block)
    def nfc_mifare_classic_close(self):                                    return self._nfc.mifare_classic_close()
    def nfc_emulate(self, tag, stop, on_event=None):                      return self._nfc.emulate(tag, stop, on_event)

    # LoRa
    def lora_capabilities(self):                                           return self._lora.capabilities()
    def lora_configure(self, freq_mhz, sf=9, bw_khz=125.0, cr=5, tx_power=14): return self._lora.configure(freq_mhz, sf, bw_khz, cr, tx_power)
    def lora_send(self, payload):                                          return self._lora.send(payload)
    def lora_receive(self, timeout_s=10.0):                                return self._lora.receive(timeout_s)

    # GPS
    def gps_read(self, timeout_s=5.0):                                     return self._lora.gps_read(timeout_s)

    # nRF24L01+
    def nrf24_capabilities(self):                                          return self._nrf24.capabilities()
    def nrf24_scan(self, on_target, stop_flag):                            return self._nrf24.scan(on_target=on_target, stop_flag=stop_flag)
    def nrf24_inject(self, target, text):                                  return self._nrf24.inject(target=target, text=text)
