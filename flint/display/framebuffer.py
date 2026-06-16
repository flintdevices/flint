import fcntl
import os
import mmap
import numpy as np
from PIL import Image
from flint.display.base import Display
from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT

FB_SIZE = DISPLAY_WIDTH * DISPLAY_HEIGHT * 2  # RGB565 = 2 bytes/pixel

# Linux VT ioctl: put the active console into graphics mode so fbcon stops writing to fb
_KDSETMODE = 0x4B3A
_KD_TEXT = 0x00
_KD_GRAPHICS = 0x01


def _vtconsole_unbound() -> bool:
    try:
        entries = os.listdir("/sys/class/vtconsole")
    except Exception:
        return False
    for entry in entries:
        try:
            with open(f"/sys/class/vtconsole/{entry}/bind") as f:
                if f.read().strip() == "1":
                    return False
        except Exception:
            pass
    return bool(entries)


def _auto_detect_fb() -> str:
    device = os.environ.get("FLINT_FB_DEVICE", "")
    if device:
        return device
    for i in range(4):
        try:
            with open(f"/sys/class/graphics/fb{i}/name") as f:
                if "st7789v_m5st" in f.read():
                    return f"/dev/fb{i}"
        except Exception:
            pass
    return "/dev/fb0"


def _rgb888_to_rgb565(img: Image.Image) -> bytes:
    arr = np.array(img.convert("RGB"), dtype=np.uint16)
    r = (arr[:, :, 0] >> 3).astype(np.uint16)
    g = (arr[:, :, 1] >> 2).astype(np.uint16)
    b = (arr[:, :, 2] >> 3).astype(np.uint16)
    rgb565 = (r << 11) | (g << 5) | b
    return rgb565.astype("<u2").tobytes()


class FramebufferDisplay(Display):
    def __init__(self):
        fb_path = _auto_detect_fb()
        if not os.path.exists(fb_path):
            raise RuntimeError(
                f"{fb_path} not found. Use FLINT_TARGET=emulator for development."
            )
        self._fd = os.open(fb_path, os.O_RDWR)
        self._mmap = mmap.mmap(
            self._fd, FB_SIZE, mmap.MAP_SHARED, mmap.PROT_WRITE | mmap.PROT_READ
        )
        self._tty_fd = None
        self._claim_console()

    def _claim_console(self) -> None:
        # If the boot-time flint-console.service already unbound vtconsole from every
        # framebuffer, fbcon cannot write to fb regardless of VT mode — KD_GRAPHICS is
        # both redundant and harmful (the ioctl triggers a VT mode-switch that causes a
        # visible glitch on the SPI panel, reproducible when running as root via sudo).
        if _vtconsole_unbound():
            return

        # vtconsole is still bound: put the active VT into graphics mode so fbcon stops
        # overwriting the framebuffer while flint owns it.
        # /dev/tty0 is crw--w---- (root:tty, 0620): root can O_RDWR, tty-group members
        # can only O_WRONLY, others cannot open it at all.  O_WRONLY suffices for ioctls.
        try:
            fd = os.open("/dev/tty0", os.O_WRONLY)
        except Exception:
            # No tty group membership or not running from a VT — fall back to the
            # boot-time flint-console.service vtconsole unbind.
            return
        try:
            fcntl.ioctl(fd, _KDSETMODE, _KD_GRAPHICS)
            self._tty_fd = fd
        except PermissionError:
            # No CAP_SYS_TTY_CONFIG and tty is not our controlling terminal
            # (e.g. launched from APPLaunch service with no controlling tty).
            # The boot-time flint-console.service vtconsole unbind handles this case.
            os.close(fd)
        except Exception as e:
            print(f"flint: could not set KD_GRAPHICS on /dev/tty0: {e}", flush=True)
            os.close(fd)

    def show(self, img: Image.Image) -> None:
        data = _rgb888_to_rgb565(img)
        self._mmap.seek(0)
        self._mmap.write(data)

    def close(self) -> None:
        if self._tty_fd is not None:
            try:
                fcntl.ioctl(self._tty_fd, _KDSETMODE, _KD_TEXT)
            except Exception:
                pass
            os.close(self._tty_fd)
            self._tty_fd = None
        self._mmap.close()
        os.close(self._fd)
