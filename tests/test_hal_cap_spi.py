"""SP1: resolve a cap's spidev path from a descriptor, loading the DT overlay
only when required and privileged. Pure logic with injected I/O — no hardware,
never runs `dtoverlay`.
"""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest

from flint.hal.cap_descriptor import CapOverlay, CapSpiDescriptor
from flint.hal.real.cap_spi import CapSpiResolver, CapSpiUnavailable


def _desc(**kw):
    base = dict(expected_dev="/dev/spidev0.2", probe_list=(), env_override=None, overlay=None)
    base.update(kw)
    return CapSpiDescriptor(**base)


_OVERLAY = CapOverlay(
    name="spi0-spidev2-gpio22-overlay",
    dtbo_path="/boot/firmware/overlays/spi0-spidev2-gpio22-overlay.dtbo",
    overlay_dir="/boot/firmware/overlays",
)


def test_returns_expected_when_present():
    r = CapSpiResolver(_desc(), device_exists=lambda p: p == "/dev/spidev0.2")
    assert r.resolve() == "/dev/spidev0.2"


def test_returns_probe_fallback():
    d = _desc(probe_list=("/dev/spidev0.1", "/dev/spidev0.0"))
    present = {"/dev/spidev0.1"}
    r = CapSpiResolver(d, device_exists=lambda p: p in present)
    assert r.resolve() == "/dev/spidev0.1"


def test_env_override_takes_precedence():
    d = _desc(env_override="LORA_SPI_DEV")
    present = {"/dev/spidev0.9", "/dev/spidev0.2"}
    r = CapSpiResolver(
        d, device_exists=lambda p: p in present, env={"LORA_SPI_DEV": "/dev/spidev0.9"}
    )
    assert r.resolve() == "/dev/spidev0.9"


def test_loads_overlay_when_missing_and_root():
    d = _desc(overlay=_OVERLAY)
    calls: list = []
    state = {"present": False}

    def exec_fn(argv):
        calls.append(argv)
        state["present"] = True
        return (0, "")

    def dev_exists(p):
        return state["present"] and p == "/dev/spidev0.2"

    r = CapSpiResolver(
        d, device_exists=dev_exists, exec_fn=exec_fn, is_root=lambda: True, sleep=lambda _s: None
    )
    assert r.resolve() == "/dev/spidev0.2"
    assert calls, "dtoverlay must be invoked"
    assert calls[0][:6] == [
        "/usr/bin/timeout", "--signal=KILL", "5s", "/usr/bin/dtoverlay", "-d", "/boot/firmware/overlays",
    ]
    assert calls[0][-1] == "spi0-spidev2-gpio22-overlay"


def test_raises_when_missing_overlay_but_not_root():
    d = _desc(overlay=_OVERLAY)
    r = CapSpiResolver(
        d, device_exists=lambda p: False, exec_fn=lambda a: (0, ""), is_root=lambda: False
    )
    with pytest.raises(CapSpiUnavailable) as exc:
        r.resolve()
    assert "config.txt" in str(exc.value)


def test_raises_when_missing_and_no_overlay():
    r = CapSpiResolver(_desc(), device_exists=lambda p: False)
    with pytest.raises(CapSpiUnavailable):
        r.resolve()


def test_raises_when_overlay_runs_but_device_absent():
    d = _desc(overlay=_OVERLAY)
    r = CapSpiResolver(
        d,
        device_exists=lambda p: False,
        exec_fn=lambda a: (0, "loaded"),
        is_root=lambda: True,
        sleep=lambda _s: None,
        attempts=3,
    )
    with pytest.raises(CapSpiUnavailable):
        r.resolve()


# ---------------------------------------------------------------------------
# Unprivileged path: the packaging-installed setuid helper loads the overlay
# ---------------------------------------------------------------------------

_HELPER_PATH = "/usr/lib/flint/helpers/flint-cap-overlay"
_HELPER_OVERLAY = CapOverlay(
    name="spi0-spidev2-gpio22-overlay",
    dtbo_path="/boot/firmware/overlays/spi0-spidev2-gpio22-overlay.dtbo",
    overlay_dir="/boot/firmware/overlays",
    helper="flint-cap-overlay",
)


def test_unprivileged_uses_setuid_helper_when_installed():
    d = _desc(overlay=_HELPER_OVERLAY)
    calls: list = []
    state = {"present": False}

    def exec_fn(argv):
        calls.append(argv)
        state["present"] = True
        return (0, "")

    r = CapSpiResolver(
        d,
        device_exists=lambda p: state["present"] and p == "/dev/spidev0.2",
        exec_fn=exec_fn,
        is_root=lambda: False,
        helper_exists=lambda p: p == _HELPER_PATH,
        sleep=lambda _s: None,
    )
    assert r.resolve() == "/dev/spidev0.2"
    assert calls == [[_HELPER_PATH]], "helper takes no arguments and is called by absolute path"


def test_root_bypasses_helper_and_runs_dtoverlay_directly():
    d = _desc(overlay=_HELPER_OVERLAY)
    calls: list = []
    state = {"present": False}

    def exec_fn(argv):
        calls.append(argv)
        state["present"] = True
        return (0, "")

    r = CapSpiResolver(
        d,
        device_exists=lambda p: state["present"] and p == "/dev/spidev0.2",
        exec_fn=exec_fn,
        is_root=lambda: True,
        helper_exists=lambda p: True,
        sleep=lambda _s: None,
    )
    r.resolve()
    assert calls[0][3] == "/usr/bin/dtoverlay"


def test_unprivileged_without_helper_explains_how_to_fix():
    d = _desc(overlay=_HELPER_OVERLAY)
    r = CapSpiResolver(
        d,
        device_exists=lambda p: False,
        exec_fn=lambda a: (0, ""),
        is_root=lambda: False,
        helper_exists=lambda p: False,
    )
    with pytest.raises(CapSpiUnavailable) as exc:
        r.resolve()
    msg = str(exc.value)
    assert "flint-cap-overlay" in msg and "config.txt" in msg


def test_helper_failure_reports_its_output():
    d = _desc(overlay=_HELPER_OVERLAY)
    r = CapSpiResolver(
        d,
        device_exists=lambda p: False,
        exec_fn=lambda a: (1, "required BSP overlay is missing: /boot/firmware/overlays/x.dtbo"),
        is_root=lambda: False,
        helper_exists=lambda p: True,
        sleep=lambda _s: None,
        attempts=2,
    )
    with pytest.raises(CapSpiUnavailable) as exc:
        r.resolve()
    assert "required BSP overlay is missing" in str(exc.value)


def test_cardputer_nfc_overlay_declares_the_setuid_helper():
    from flint.hal.boards.cardputer import CARDPUTER_PROFILE
    assert CARDPUTER_PROFILE.nfc_pins.overlay.helper == "flint-cap-overlay"
