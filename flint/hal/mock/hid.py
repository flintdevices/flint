import logging

from flint.hal.ports import HidPort

_log = logging.getLogger(__name__)


class MockHidHAL(HidPort):
    def inject(self, script: str, layout: str = "us") -> None:
        if not script:
            return
        for line in script.splitlines():
            _log.debug("[HID mock] layout=%s  %s", layout, line)
