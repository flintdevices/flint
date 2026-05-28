import os
import mmap
import numpy as np
from PIL import Image
from flint.display.base import Display
from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT

FB_SIZE = DISPLAY_WIDTH * DISPLAY_HEIGHT * 2  # RGB565 = 2 bytes/pixel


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

    def show(self, img: Image.Image) -> None:
        data = _rgb888_to_rgb565(img)
        self._mmap.seek(0)
        self._mmap.write(data)

    def close(self) -> None:
        self._mmap.close()
        os.close(self._fd)
