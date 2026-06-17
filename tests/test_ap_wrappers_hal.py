from flint.hal.mock.wifi import MockWifiHAL


def test_wifi_ap_up_returns_none():
    hal = MockWifiHAL()
    result = hal.ap_up("wlan1", "192.168.4.1/24")
    assert result is None


def test_wifi_ap_down_returns_none():
    hal = MockWifiHAL()
    result = hal.ap_down("wlan1")
    assert result is None


def test_wifi_nat_up_returns_none():
    hal = MockWifiHAL()
    result = hal.nat_up("wlan1")
    assert result is None


def test_wifi_nat_down_returns_none():
    hal = MockWifiHAL()
    result = hal.nat_down()
    assert result is None
