import logging

from flint.hal.ports import HidPort

_log = logging.getLogger(__name__)


class MockHidHAL(HidPort):
    def __init__(self) -> None:
        self.last_gadget_config: dict[str, str] | None = None
        self.bound = False

    def inject(self, script: str, layout: str = "us") -> None:
        if not script:
            return
        for line in script.splitlines():
            _log.debug("[HID mock] layout=%s  %s", layout, line)

    def configure_gadget(self, manufacturer: str, product: str, vid: str, pid: str) -> None:
        self.last_gadget_config = {
            "manufacturer": manufacturer, "product": product, "vid": vid, "pid": pid,
        }
        _log.debug("[HID mock] configure_gadget manufacturer=%s product=%s vid=%s pid=%s",
                   manufacturer, product, vid, pid)

    def bind_gadget(self) -> None:
        self.bound = True
        _log.debug("[HID mock] bind_gadget")

    def unbind_gadget(self) -> None:
        self.bound = False
        _log.debug("[HID mock] unbind_gadget")
