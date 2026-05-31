import inspect
import os

os.environ["FLINT_MOCK_HAL"] = "1"

import pytest

from flint.hal.base import FlintHAL
from flint.hal.factory import get_hal


def test_wifi_sniff_eapol_abstract_on_base():
    assert hasattr(FlintHAL, "wifi_sniff_eapol")
    assert getattr(
        inspect.getattr_static(FlintHAL, "wifi_sniff_eapol"),
        "__isabstractmethod__",
        False,
    )


def test_wifi_inject_eapol_msg1_abstract_on_base():
    assert hasattr(FlintHAL, "wifi_inject_eapol_msg1")
    assert getattr(
        inspect.getattr_static(FlintHAL, "wifi_inject_eapol_msg1"),
        "__isabstractmethod__",
        False,
    )


def test_mock_wifi_sniff_eapol_calls_callback():
    hal = get_hal()
    frames: list[dict] = []

    def on_frame(f: dict) -> None:
        frames.append(f)

    called_stop = False

    def stop_flag() -> bool:
        nonlocal called_stop
        called_stop = True
        return True  # stop immediately after first batch

    hal.wifi_sniff_eapol("wlan0mon", on_frame, stop_flag)

    assert len(frames) > 0
    first = frames[0]
    assert "bssid" in first
    assert "client_mac" in first
    assert "msg_num" in first
    assert "channel" in first
    assert first["msg_num"] in (1, 2, 3, 4)


def test_mock_wifi_inject_eapol_msg1_does_not_raise():
    hal = get_hal()
    hal.wifi_inject_eapol_msg1(
        interface="wlan0mon",
        bssid="AA:BB:CC:DD:EE:01",
        client_mac="11:22:33:44:55:66",
        channel=6,
    )
