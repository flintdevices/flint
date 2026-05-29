import logging

_log = logging.getLogger(__name__)


class MockHidHAL:
    def inject(self, script: str, layout: str = "us") -> None:
        if not script:
            return
        for line in script.splitlines():
            _log.debug("[HID mock] layout=%s  %s", layout, line)
