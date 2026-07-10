import time

from flint.hal.ports import LoraPort

_MOCK_PACKETS: list[dict] = [
    {"payload": b"FLINT-BEACON\x01\x00\x01", "rssi": -87, "snr": 7.5, "freq_error_hz": 120},
    {"payload": b"HELLO LORA WORLD", "rssi": -102, "snr": 4.25, "freq_error_hz": -340},
    {"payload": b"\xde\xad\xbe\xef\x01\x02\x03\x04", "rssi": -75, "snr": 11.0, "freq_error_hz": 55},
]

_MOCK_GPS_FIX: dict = {
    "lat": -23.5505,
    "lon": -46.6333,
    "alt_m": 760.0,
    "satellites": 8,
    "hdop": 1.2,
    "speed_kmh": 0.0,
}


class MockLoraHAL(LoraPort):
    def __init__(self) -> None:
        self._packet_index: int = 0
        self._freq_mhz: float = 915.0
        self._sf: int = 9
        self._bw_khz: float = 125.0
        self._cr: int = 5
        self._tx_power: int = 14

    def capabilities(self) -> dict:
        return {"has_lora": True, "has_gps": True, "freq_min_mhz": 868.0, "freq_max_mhz": 923.0}

    def configure(self, freq_mhz: float, sf: int = 9, bw_khz: float = 125.0, cr: int = 5, tx_power: int = 14) -> None:
        self._freq_mhz = freq_mhz
        self._sf = sf
        self._bw_khz = bw_khz
        self._cr = cr
        self._tx_power = tx_power

    def send(self, payload: bytes) -> None:
        time.sleep(0.001)

    def receive(self, timeout_s: float = 10.0) -> "dict | None":
        time.sleep(0.001)
        pkt = dict(_MOCK_PACKETS[self._packet_index % len(_MOCK_PACKETS)])
        self._packet_index += 1
        return pkt

    def gps_read(self, timeout_s: float = 5.0) -> "dict | None":
        time.sleep(0.001)
        return dict(_MOCK_GPS_FIX)
