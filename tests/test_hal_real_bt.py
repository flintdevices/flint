"""Tests for RealBtHAL using a fake exec_fn (no hardware required)."""
import pytest
from flint.hal.real.bt import RealBtHAL
from flint.core.errors import FlintHWUnavailableError


def _make_exec(responses: dict):
    """Returns an exec_fn that dispatches by longest matching prefix."""
    sorted_responses = sorted(responses.items(), key=lambda kv: len(kv[0]), reverse=True)

    def exec_fn(argv: list[str]) -> tuple[int, str]:
        full = " ".join(argv)
        for pattern, (code, out) in sorted_responses:
            if full.startswith(pattern):
                return (code, out)
        return (0, "")
    return exec_fn


def test_findmy_advertise_raises_when_hcitool_cmd_fails():
    # e.g. the adapter is rfkill-blocked or down: hcitool exits non-zero but
    # does not raise — the failure must surface as FlintHWUnavailableError,
    # not be swallowed.
    exec_fn = _make_exec({
        "sudo hcitool -i hci0 cmd": (1, "Could not send cmd: Network is down"),
    })
    hal = RealBtHAL(exec_fn=exec_fn)

    with pytest.raises(FlintHWUnavailableError):
        hal.findmy_advertise(b"\x00" * 31, "C8:AB:CD:EF:12:34", 2000)


def test_findmy_advertise_succeeds_when_hcitool_cmd_ok():
    exec_fn = _make_exec({
        "sudo hcitool -i hci0 cmd": (0, ""),
    })
    hal = RealBtHAL(exec_fn=exec_fn)

    hal.findmy_advertise(b"\x00" * 31, "C8:AB:CD:EF:12:34", 2000)  # no raise
