"""E-ink display backend for Waveshare 2.13" V4 (SSD1680 controller).

Pin wiring (Waveshare HAT standard on RPi GPIO header):
  RST  → GPIO 17
  DC   → GPIO 25
  CS   → GPIO  8  (SPI0 CE0, controlled by spidev)
  BUSY → GPIO 24
  MOSI → GPIO 10  (SPI0, managed by spidev)
  CLK  → GPIO 11  (SPI0, managed by spidev)

Full refresh ~2 s, partial refresh ~0.3 s.
"""
from __future__ import annotations
import time
from PIL import Image
from flint.display.base import Display

# SSD1680 commands
_SW_RESET         = 0x12
_DRIVER_OUTPUT    = 0x01
_DATA_ENTRY_MODE  = 0x11
_SET_RAM_X        = 0x44
_SET_RAM_Y        = 0x45
_BORDER_WAVEFORM  = 0x3C
_TEMP_SENSOR      = 0x18
_DISPLAY_UPDATE_2 = 0x22
_WRITE_RAM_BW     = 0x24
_MASTER_ACTIVATE  = 0x20
_RAM_X_COUNTER    = 0x4E
_RAM_Y_COUNTER    = 0x4F

# GPIO pins (HAT standard)
_PIN_RST  = 17
_PIN_DC   = 25
_PIN_BUSY = 24


def rgb_to_1bit(img: Image.Image) -> bytes:
    """Convert a landscape 250×122 PIL image to SSD1680 column-major 1-bit buffer.

    SSD1680 RAM layout for Waveshare 2.13" V4 in landscape:
      - X axis = short axis = 122 pixels = 16 bytes (128 bits, 122 active)
      - Y axis = long axis  = 250 positions
      - Buffer size = 250 × 16 = 4000 bytes
      - pixel at (col=c, row=r) → buf[c * 16 + r // 8], bit (0x80 >> (r % 8))
      - White = 1, Black = 0

    The long axis (image columns → SSD1680 gates) runs opposite to the panel's
    physical gate-scan direction, so the image is flipped left-right before
    packing to render text in the correct (non-mirrored) orientation.
    """
    # Threshold (no dithering): a dithered dark UI background scatters white
    # dots across the panel. A hard 50% threshold yields clean solid regions.
    mono = img.convert("1", dither=Image.Dither.NONE).transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    w, h = mono.size            # w=250 (cols), h=122 (rows)
    row_bytes = (h + 7) // 8   # 16 bytes for the 122-pixel X axis
    buf = bytearray([0xFF] * (w * row_bytes))   # default white
    pixels = mono.load()
    assert pixels is not None
    for c in range(w):          # image column → SSD1680 Y position
        for r in range(h):      # image row → SSD1680 X bit position
            if not pixels[c, r]:    # black pixel → clear bit
                buf[c * row_bytes + r // 8] &= ~(0x80 >> (r % 8))
    return bytes(buf)


class EinkDisplay(Display):
    """Waveshare 2.13" V4 (SSD1680) display backend.

    Transparently drops frames that arrive faster than refresh_interval_ms.
    """

    def __init__(self, caps) -> None:
        self._w   = caps.display_width   # 250
        self._h   = caps.display_height  # 122
        self.refresh_interval_ms = caps.display_refresh_interval_ms  # 2000
        self._last_refresh_at: float = 0.0
        self._last_buf: bytes | None = None

        import spidev
        import RPi.GPIO as GPIO

        self._gpio = GPIO
        GPIO.setmode(GPIO.BCM)
        GPIO.setwarnings(False)
        GPIO.setup(_PIN_RST,  GPIO.OUT)
        GPIO.setup(_PIN_DC,   GPIO.OUT)
        GPIO.setup(_PIN_BUSY, GPIO.IN)

        self._spi = spidev.SpiDev()
        self._spi.open(0, 0)              # bus=0, device=0 (CE0)
        self._spi.max_speed_hz = 4_000_000
        self._spi.mode = 0b00

        self._hw_init()
        self._full_refresh(bytes([0xFF] * (self._w * ((self._h + 7) // 8))))

    def show(self, img: Image.Image) -> None:
        now = time.monotonic()
        elapsed_ms = (now - self._last_refresh_at) * 1000
        if elapsed_ms < self.refresh_interval_ms:
            return   # drop frame — too soon

        if img.width != self._w or img.height != self._h:
            img = img.resize((self._w, self._h), Image.Resampling.NEAREST)
        buf = rgb_to_1bit(img)
        if buf == self._last_buf:
            return   # content unchanged — skip refresh, avoids periodic flash
        self._full_refresh(buf)
        self._last_buf = buf
        self._last_refresh_at = time.monotonic()

    def close(self) -> None:
        white_buf = bytes([0xFF] * (self._w * ((self._h + 7) // 8)))
        self._full_refresh(white_buf)
        self._deep_sleep()
        self._spi.close()
        self._gpio.cleanup()

    def _send_cmd(self, cmd: int) -> None:
        self._gpio.output(_PIN_DC, self._gpio.LOW)
        self._spi.xfer2([cmd])

    def _send_data(self, data) -> None:
        self._gpio.output(_PIN_DC, self._gpio.HIGH)
        if isinstance(data, int):
            self._spi.xfer2([data])
        else:
            chunk = 4096
            data = bytes(data)
            for i in range(0, len(data), chunk):
                self._spi.xfer2(list(data[i:i + chunk]))

    def _wait_busy(self, timeout: float = 10.0) -> None:
        deadline = time.monotonic() + timeout
        while self._gpio.input(_PIN_BUSY) == self._gpio.HIGH:
            if time.monotonic() > deadline:
                raise TimeoutError("EinkDisplay: BUSY pin did not clear")
            time.sleep(0.01)

    def _hw_reset(self) -> None:
        self._gpio.output(_PIN_RST, self._gpio.HIGH)
        time.sleep(0.1)
        self._gpio.output(_PIN_RST, self._gpio.LOW)
        time.sleep(0.002)
        self._gpio.output(_PIN_RST, self._gpio.HIGH)
        time.sleep(0.1)

    def _hw_init(self) -> None:
        self._hw_reset()
        self._send_cmd(_SW_RESET)
        self._wait_busy()

        # Driver output: gate lines = long axis = w-1 = 249
        self._send_cmd(_DRIVER_OUTPUT)
        self._send_data((self._w - 1) & 0xFF)
        self._send_data((self._w - 1) >> 8)
        self._send_data(0x00)

        # Data entry: Y-increment, X-increment
        self._send_cmd(_DATA_ENTRY_MODE)
        self._send_data(0x03)

        # RAM X window: short axis = h=122 → 16 bytes → 0x00..0x0F
        row_bytes = (self._h + 7) // 8
        self._send_cmd(_SET_RAM_X)
        self._send_data(0x00)
        self._send_data(row_bytes - 1)

        # RAM Y window: long axis = w=250 → 0..249
        self._send_cmd(_SET_RAM_Y)
        self._send_data(0x00)
        self._send_data(0x00)
        self._send_data((self._w - 1) & 0xFF)
        self._send_data((self._w - 1) >> 8)

        self._send_cmd(_BORDER_WAVEFORM)
        self._send_data(0x05)

        self._send_cmd(_TEMP_SENSOR)
        self._send_data(0x80)

        self._send_cmd(_RAM_X_COUNTER)
        self._send_data(0x00)
        self._send_cmd(_RAM_Y_COUNTER)
        self._send_data(0x00)
        self._send_data(0x00)

        self._wait_busy()

    def _full_refresh(self, buf: bytes) -> None:
        self._send_cmd(_RAM_X_COUNTER)
        self._send_data(0x00)
        self._send_cmd(_RAM_Y_COUNTER)
        self._send_data(0x00)
        self._send_data(0x00)

        self._send_cmd(_WRITE_RAM_BW)
        self._send_data(buf)

        self._send_cmd(_DISPLAY_UPDATE_2)
        self._send_data(0xF7)
        self._send_cmd(_MASTER_ACTIVATE)
        self._wait_busy()

    def _deep_sleep(self) -> None:
        self._send_cmd(0x10)   # Deep Sleep mode 1: retain RAM
        self._send_data(0x01)
