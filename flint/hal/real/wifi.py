class RealWifiHAL:
    def scan(self) -> list[dict]:
        # TODO: implement with scapy / iw
        return []

    def connect(self, ssid: str, password: str) -> None:
        pass

    def disconnect(self) -> None:
        pass

    def monitor_mode(self, interface: str) -> None:
        pass

    def disable_monitor_mode(self, interface: str) -> None:
        pass
