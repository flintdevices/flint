from pixie.status_provider import StatusProvider, MockStatusProvider


def test_mock_status_provider_defaults():
    s = MockStatusProvider()
    assert s.module_name == "MOCK"
    assert s.battery == 100
    assert s.time_str == "00:00"
    assert s.status_icons == []
    assert s.charging is False


def test_mock_status_provider_custom():
    s = MockStatusProvider(
        module_name="WIFI", battery=42, time_str="13:37", status_icons=[""], charging=True,
    )
    assert s.module_name == "WIFI"
    assert s.battery == 42
    assert s.time_str == "13:37"
    assert s.status_icons == [""]
    assert s.charging is True


def test_battery_can_be_none():
    s = MockStatusProvider(battery=None)
    assert s.battery is None


def test_mock_satisfies_protocol():
    s: StatusProvider = MockStatusProvider()
    assert isinstance(s.module_name, str)
    assert isinstance(s.time_str, str)
    assert isinstance(s.status_icons, list)
    assert isinstance(s.charging, bool)
