import os
os.environ["FLINT_MOCK_HAL"] = "1"

from tools.wifi._airodump import oui_lookup, parse_airodump_csv

_AP_SECTION = (
    "BSSID, First time seen, Last time seen, channel, Speed, Privacy, "
    "Cipher, Authentication, Power, # beacons, # IV, LAN IP, ID-length, ESSID, Key\n"
    "AA:BB:CC:DD:EE:01, 2026-01-01 00:00:00, 2026-01-01 00:01:00, 6, 54, "
    "WPA2, CCMP, PSK, -45, 120, 0, 0.0.0.0, 8, FlintLab, \n"
    "AA:BB:CC:DD:EE:02, 2026-01-01 00:00:00, 2026-01-01 00:01:00, 11, 54, "
    "WEP, WEP, SKA, -80, 40, 0, 0.0.0.0, 0, , \n"
)

_CLIENT_SECTION = (
    "Station MAC, First time seen, Last time seen, Power, # packets, BSSID, Probed ESSIDs\n"
    "11:22:33:44:55:66, 2026-01-01 00:00:00, 2026-01-01 00:01:00, -55, 42, "
    "AA:BB:CC:DD:EE:01, SomeProbe\n"
)

_CSV = _AP_SECTION + "\n" + _CLIENT_SECTION


def test_parse_ap_section_captures_power_and_essid(tmp_path):
    path = tmp_path / "capture-01.csv"
    path.write_text(_CSV)

    clients, aps = parse_airodump_csv(str(path))

    ap = aps["AA:BB:CC:DD:EE:01"]
    assert ap["essid"] == "FlintLab"
    assert ap["channel"] == 6
    assert ap["encryption"] == "WPA2"
    assert ap["power"] == -45


def test_parse_ap_section_blank_essid_is_hidden(tmp_path):
    path = tmp_path / "capture-02.csv"
    path.write_text(_CSV)

    _, aps = parse_airodump_csv(str(path))

    assert aps["AA:BB:CC:DD:EE:02"]["essid"] == "<hidden>"
    assert aps["AA:BB:CC:DD:EE:02"]["power"] == -80


def test_parse_client_section(tmp_path):
    path = tmp_path / "capture-03.csv"
    path.write_text(_CSV)

    clients, _ = parse_airodump_csv(str(path))

    assert len(clients) == 1
    cl = clients[0]
    assert cl["mac"] == "11:22:33:44:55:66"
    assert cl["bssid"] == "AA:BB:CC:DD:EE:01"
    assert cl["power"] == -55
    assert cl["packets"] == 42
    assert cl["probes"] == ["SomeProbe"]
    assert cl["essid"] == "FlintLab"


def test_parse_missing_file_returns_empty(tmp_path):
    clients, aps = parse_airodump_csv(str(tmp_path / "nope.csv"))
    assert clients == []
    assert aps == {}


def test_oui_lookup_known_and_unknown():
    assert oui_lookup("FC:F5:C4:00:00:00") == "Apple"
    assert oui_lookup("00:00:00:00:00:00") == ""
