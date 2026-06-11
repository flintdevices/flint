"""LIRC2 kernel interface helpers — IR TX and RX via /dev/lircN."""
from __future__ import annotations

import array
import fcntl
import os
import select
import struct

# ioctl request codes (linux/lirc.h)
LIRC_SET_SEND_CARRIER: int = 0x40046913
LIRC_GET_REC_CARRIER: int  = 0x80046919

# LIRC2 uint32 type masks
_LIRC_MODE2_PULSE:   int = 0x00000000
_LIRC_MODE2_SPACE:   int = 0x02000000
_LIRC_MODE2_TIMEOUT: int = 0x03000000
_LIRC_MODE2_MASK:    int = 0xFF000000
_LIRC_DURATION_MASK: int = 0x00FFFFFF

_DEFAULT_FREQ: int = 38000
_READ_CHUNK: int = 512  # bytes per os.read call


def lirc_send(dev: str, pattern: bytes, freq_hz: int = _DEFAULT_FREQ) -> None:
    """Transmit IR pulse pattern via LIRC2 device.

    pattern: alternating uint16 BE mark/space durations in microseconds,
             starting with a mark.
    """
    fd = os.open(dev, os.O_WRONLY)
    try:
        fcntl.ioctl(fd, LIRC_SET_SEND_CARRIER, freq_hz)
        words = array.array("I")
        n = len(pattern) // 2
        for i in range(n):
            duration = struct.unpack_from(">H", pattern, i * 2)[0]
            if i % 2 == 0:
                words.append(_LIRC_MODE2_PULSE | duration)
            else:
                words.append(_LIRC_MODE2_SPACE | duration)
        os.write(fd, words.tobytes())
    finally:
        os.close(fd)


def lirc_receive(dev: str, timeout: float) -> dict | None:
    """Receive one IR burst from LIRC2 device.

    Returns {"freq": int, "data": bytes} or None on timeout.
    data: alternating uint16 BE mark/space durations in microseconds.
    """
    fd = os.open(dev, os.O_RDONLY | os.O_NONBLOCK)
    try:
        ready, _, _ = select.select([fd], [], [], timeout)
        if not ready:
            return None

        durations: list[int] = []
        while True:
            chunk = os.read(fd, _READ_CHUNK)
            if not chunk:
                break
            for i in range(0, len(chunk), 4):
                word = struct.unpack_from("I", chunk, i)[0]
                word_type = word & _LIRC_MODE2_MASK
                if word_type == _LIRC_MODE2_TIMEOUT:
                    break
                durations.append(word & _LIRC_DURATION_MASK)
            else:
                continue
            break

        if not durations:
            return None

        try:
            freq = fcntl.ioctl(fd, LIRC_GET_REC_CARRIER, 0)
        except OSError:
            freq = 0
        if not freq:
            freq = _DEFAULT_FREQ

        data = b"".join(struct.pack(">H", min(d, 65535)) for d in durations)
        return {"freq": freq, "data": data}
    finally:
        os.close(fd)
