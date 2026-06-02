import os
from flint.hal.base import FlintHAL
from flint.hal.capabilities import DeviceCapabilities
from flint.config import FLINT_TARGET, TARGET_FLIPPERONE, DISPLAY_WIDTH, DISPLAY_HEIGHT


class MockHAL(FlintHAL):
    def __init__(self):
        from flint.hal.mock.wifi import MockWifiHAL
        from flint.hal.mock.bt import MockBtHAL
        from flint.hal.mock.ir import MockIrHAL
        from flint.hal.mock.storage import MockStorageHAL
        from flint.hal.mock.sys_ import MockSysHAL
        from flint.hal.mock.hid import MockHidHAL
        from flint.hal.mock.rf import MockRfHAL
        from flint.hal.mock.nfc import MockNfcHAL
        from flint.hal.mock.lora import MockLoraHAL
        self._wifi    = MockWifiHAL()
        self._bt      = MockBtHAL()
        self._ir      = MockIrHAL()
        self._storage = MockStorageHAL()
        self._sys     = MockSysHAL()
        self._hid     = MockHidHAL()
        self._rf      = MockRfHAL()
        self._nfc     = MockNfcHAL()
        self._lora    = MockLoraHAL()

    def wifi_scan(self):                             return self._wifi.scan()
    def wifi_connect(self, ssid, password):          return self._wifi.connect(ssid, password)
    def wifi_disconnect(self):                       return self._wifi.disconnect()
    def wifi_enable(self):                           return self._wifi.enable()
    def wifi_disable(self):                          return self._wifi.disable()
    def wifi_status(self) -> dict:                   return self._wifi.status()
    def wifi_monitor_mode(self, interface):          return self._wifi.monitor_mode(interface)
    def wifi_disable_monitor_mode(self, interface):  return self._wifi.disable_monitor_mode(interface)
    def wifi_sniff_probes(self, interface, callback): return self._wifi.sniff_probes(interface, callback)
    def wifi_sniff_packets(self, interface, on_tick, stop_flag): return self._wifi.sniff_packets(interface, on_tick, stop_flag)
    def wifi_sniff_beacons(self, interface, on_beacon, stop_flag): return self._wifi.sniff_beacons(interface, on_beacon, stop_flag)
    def wifi_sniff_eapol(self, interface, on_frame, stop_flag): return self._wifi.sniff_eapol(interface, on_frame, stop_flag)
    def wifi_inject_eapol_msg1(self, interface, bssid, client_mac, channel): return self._wifi.inject_eapol_msg1(interface, bssid, client_mac, channel)
    def wifi_sniff_pwnagotchi(self, interface, on_peer, stop_flag): return self._wifi.sniff_pwnagotchi(interface, on_peer, stop_flag)
    def bt_scan(self):                               return self._bt.scan()
    def bt_advertise(self, name):                    return self._bt.advertise(name)
    def bt_stop_advertise(self):                     return self._bt.stop_advertise()
    def ir_send(self, pattern, freq_hz=38000):       return self._ir.send(pattern, freq_hz)
    def ir_receive(self, timeout):                   return self._ir.receive(timeout)
    def storage_get(self, ctx, tool_id, key):        return self._storage.get(ctx, tool_id, key)
    def storage_set(self, ctx, tool_id, key, value): return self._storage.set(ctx, tool_id, key, value)
    def storage_delete(self, ctx, tool_id, key):     return self._storage.delete(ctx, tool_id, key)
    def hid_inject(self, script, layout="us"):           return self._hid.inject(script, layout)
    def sys_exec(self, argv):                            return self._sys.exec(argv)
    def sys_memory_mb(self):                             return self._sys.memory_mb()
    def sys_cpu_percent(self):                           return self._sys.cpu_percent()
    def sys_net_interfaces(self):                        return self._sys.net_interfaces()
    def sys_temp_celsius(self):                          return self._sys.temp_celsius()
    def sys_disk_gb(self):                               return self._sys.disk_gb()
    def sys_uptime_seconds(self):                        return self._sys.uptime_seconds()
    def sys_load_avg(self):                              return self._sys.load_avg()
    def sys_net_rates(self):                             return self._sys.net_rates()
    def sys_iface_ips(self):                             return self._sys.iface_ips()
    def rf_capabilities(self):                        return self._rf.capabilities()
    def rf_scan_freq(self, freq_mhz, timeout_s=5.0):  return self._rf.scan_freq(freq_mhz, timeout_s)
    def rf_receive(self, freq_mhz, timeout_s=10.0):   return self._rf.receive(freq_mhz, timeout_s)
    def rf_transmit(self, signal, freq_mhz):          return self._rf.transmit(signal, freq_mhz)
    def nfc_capabilities(self):                       return self._nfc.capabilities()
    def nfc_scan(self, timeout_s=3.0):                return self._nfc.scan(timeout_s)
    def lora_capabilities(self):                      return self._lora.capabilities()
    def lora_configure(self, freq_mhz, sf=9, bw_khz=125.0, cr=5, tx_power=14): return self._lora.configure(freq_mhz, sf, bw_khz, cr, tx_power)
    def lora_send(self, payload):                     return self._lora.send(payload)
    def lora_receive(self, timeout_s=10.0):           return self._lora.receive(timeout_s)
    def gps_read(self, timeout_s=5.0):                return self._lora.gps_read(timeout_s)
    def capabilities(self) -> DeviceCapabilities:
        return DeviceCapabilities(
            has_keyboard=(FLINT_TARGET != TARGET_FLIPPERONE),
            display_width=DISPLAY_WIDTH,
            display_height=DISPLAY_HEIGHT,
        )


def get_hal() -> FlintHAL:
    use_mock = os.environ.get("FLINT_MOCK_HAL", "0") == "1"
    if use_mock:
        return MockHAL()
    from flint.hal.real.wifi import RealWifiHAL
    from flint.hal.real.hid import RealHidHAL
    from flint.hal.real.sys_ import RealSysHAL
    from flint.hal.mock.bt import MockBtHAL
    from flint.hal.mock.ir import MockIrHAL
    from flint.hal.mock.storage import MockStorageHAL

    class RealHAL(FlintHAL):
        def __init__(self):
            from flint.hal.real.rf import RealRfHAL
            from flint.hal.real.nfc import RealNfcHAL
            from flint.hal.real.lora import RealLoraHAL
            self._sys     = RealSysHAL()
            self._wifi    = RealWifiHAL(exec_fn=self._sys.exec)
            self._bt      = MockBtHAL()
            self._ir      = MockIrHAL()
            self._storage = MockStorageHAL()
            self._hid     = RealHidHAL()
            self._rf      = RealRfHAL(exec_fn=self._sys.exec)
            self._nfc     = RealNfcHAL()
            self._lora    = RealLoraHAL()

        def wifi_scan(self):                             return self._wifi.scan()
        def wifi_connect(self, ssid, password):          return self._wifi.connect(ssid, password)
        def wifi_disconnect(self):                       return self._wifi.disconnect()
        def wifi_enable(self):                           return self._wifi.enable()
        def wifi_disable(self):                          return self._wifi.disable()
        def wifi_status(self) -> dict:                   return self._wifi.status()
        def wifi_monitor_mode(self, interface):          return self._wifi.monitor_mode(interface)
        def wifi_disable_monitor_mode(self, interface):  return self._wifi.disable_monitor_mode(interface)
        def wifi_sniff_probes(self, interface, callback): return self._wifi.sniff_probes(interface, callback)
        def wifi_sniff_packets(self, interface, on_tick, stop_flag): return self._wifi.sniff_packets(interface, on_tick, stop_flag)
        def wifi_sniff_beacons(self, interface, on_beacon, stop_flag): return self._wifi.sniff_beacons(interface, on_beacon, stop_flag)
        def wifi_sniff_eapol(self, interface, on_frame, stop_flag): return self._wifi.sniff_eapol(interface, on_frame, stop_flag)
        def wifi_inject_eapol_msg1(self, interface, bssid, client_mac, channel): return self._wifi.inject_eapol_msg1(interface, bssid, client_mac, channel)
        def wifi_sniff_pwnagotchi(self, interface, on_peer, stop_flag): return self._wifi.sniff_pwnagotchi(interface, on_peer, stop_flag)
        def bt_scan(self):                               return self._bt.scan()
        def bt_advertise(self, name):                    return self._bt.advertise(name)
        def bt_stop_advertise(self):                     return self._bt.stop_advertise()
        def ir_send(self, pattern, freq_hz=38000):       return self._ir.send(pattern, freq_hz)
        def ir_receive(self, timeout):                   return self._ir.receive(timeout)
        def storage_get(self, ctx, tool_id, key):        return self._storage.get(ctx, tool_id, key)
        def storage_set(self, ctx, tool_id, key, value): return self._storage.set(ctx, tool_id, key, value)
        def storage_delete(self, ctx, tool_id, key):     return self._storage.delete(ctx, tool_id, key)
        def hid_inject(self, script, layout="us"):       return self._hid.inject(script, layout)
        def sys_exec(self, argv):                        return self._sys.exec(argv)
        def sys_memory_mb(self):                         return self._sys.memory_mb()
        def sys_cpu_percent(self):                       return self._sys.cpu_percent()
        def sys_net_interfaces(self):                    return self._sys.net_interfaces()
        def sys_temp_celsius(self):                      return self._sys.temp_celsius()
        def sys_disk_gb(self):                           return self._sys.disk_gb()
        def sys_uptime_seconds(self):                    return self._sys.uptime_seconds()
        def sys_load_avg(self):                          return self._sys.load_avg()
        def sys_net_rates(self):                         return self._sys.net_rates()
        def sys_iface_ips(self):                         return self._sys.iface_ips()
        def rf_capabilities(self):                        return self._rf.capabilities()
        def rf_scan_freq(self, freq_mhz, timeout_s=5.0):  return self._rf.scan_freq(freq_mhz, timeout_s)
        def rf_receive(self, freq_mhz, timeout_s=10.0):   return self._rf.receive(freq_mhz, timeout_s)
        def rf_transmit(self, signal, freq_mhz):          return self._rf.transmit(signal, freq_mhz)
        def nfc_capabilities(self):                       return self._nfc.capabilities()
        def nfc_scan(self, timeout_s=3.0):                return self._nfc.scan(timeout_s)
        def lora_capabilities(self):                      return self._lora.capabilities()
        def lora_configure(self, freq_mhz, sf=9, bw_khz=125.0, cr=5, tx_power=14): return self._lora.configure(freq_mhz, sf, bw_khz, cr, tx_power)
        def lora_send(self, payload):                     return self._lora.send(payload)
        def lora_receive(self, timeout_s=10.0):           return self._lora.receive(timeout_s)
        def gps_read(self, timeout_s=5.0):                return self._lora.gps_read(timeout_s)
        def capabilities(self) -> DeviceCapabilities:
            return DeviceCapabilities(
                has_keyboard=(FLINT_TARGET != TARGET_FLIPPERONE),
                display_width=DISPLAY_WIDTH,
                display_height=DISPLAY_HEIGHT,
            )

    return RealHAL()
