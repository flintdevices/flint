from tools.wifi.shell_tools.airodump_ng_parser import AirodumpParser

_AP_HEADER = " BSSID, First time seen, Last time seen, channel, Speed, Privacy, Cipher, Authentication, Power, # beacons, # IV, LAN IP, ID-length, ESSID, Key"
_CLIENT_HEADER = " Station MAC, First time seen, Last time seen, Power, # packets, BSSID, Probed ESSIDs"
_AP_ROW = " AA:BB:CC:DD:EE:FF, 2024-01-01 10:00:00, 2024-01-01 10:01:00,  6,  54, WPA2, CCMP, PSK, -65,      100,    500,   0.  0.  0.  0,  8, MyNetwork, "
_CLIENT_ROW = " 11:22:33:44:55:66, 2024-01-01 10:00:00, 2024-01-01 10:01:00, -70,     50, AA:BB:CC:DD:EE:FF, MyNetwork"


def _make_parser() -> AirodumpParser:
    return AirodumpParser()


def test_initial_state():
    p = _make_parser()
    assert p.stats.aps == []
    assert p.stats.clients == []


def test_feed_ap_header_switches_section():
    p = _make_parser()
    p.feed(_AP_HEADER)
    assert p._section == "ap"


def test_feed_client_header_switches_section():
    p = _make_parser()
    p.feed(_AP_HEADER)
    p.feed("")
    p.feed(_CLIENT_HEADER)
    assert p._section == "client"


def test_feed_ap_row_creates_entry():
    p = _make_parser()
    p.feed(_AP_HEADER)
    p.feed(_AP_ROW)
    assert len(p.stats.aps) == 1
    ap = p.stats.aps[0]
    assert ap.bssid == "AA:BB:CC:DD:EE:FF"
    assert ap.essid == "MyNetwork"
    assert ap.channel == 6
    assert ap.power == -65
    assert ap.privacy == "WPA2"
    assert ap.beacons == 100
    assert ap.data == 500


def test_feed_ap_row_updates_existing():
    p = _make_parser()
    p.feed(_AP_HEADER)
    p.feed(_AP_ROW)
    updated = _AP_ROW.replace("    100", "    200")
    p.feed(updated)
    assert len(p.stats.aps) == 1
    assert p.stats.aps[0].beacons == 200


def test_feed_client_row_creates_entry():
    p = _make_parser()
    p.feed(_AP_HEADER)
    p.feed("")
    p.feed(_CLIENT_HEADER)
    p.feed(_CLIENT_ROW)
    assert len(p.stats.clients) == 1
    c = p.stats.clients[0]
    assert c.mac == "11:22:33:44:55:66"
    assert c.bssid == "AA:BB:CC:DD:EE:FF"
    assert c.power == -70
    assert c.packets == 50


def test_feed_ignores_blank_lines():
    p = _make_parser()
    p.feed("")
    p.feed("   ")
    assert p.stats.aps == []
