"""LIRC2 kernel interface helpers — IR TX and RX via /dev/lircN.

Wire format (linux/lirc.h):
  * TX (``write``, LIRC_MODE_PULSE): an array of native-endian ``unsigned int``
    holding *plain* alternating pulse/space durations in microseconds, starting
    with a pulse. The kernel rejects an even number of samples (EINVAL) and more
    than LIRCBUF_SIZE of them. No type bits — those exist only on the RX side.
  * RX (``read``, LIRC_MODE_MODE2): ``unsigned int`` words whose top byte is the
    type (SPACE / PULSE / FREQUENCY / TIMEOUT / OVERFLOW) and low 24 bits the value.
"""
from __future__ import annotations

import array
import errno
import fcntl
import glob
import os
import select
import struct
import time

# ioctl request codes (linux/lirc.h)
LIRC_GET_FEATURES: int = 0x80046900       # _IOR('i', 0x00, __u32)
LIRC_SET_SEND_CARRIER: int = 0x40046913   # _IOW('i', 0x13, __u32)
LIRC_SET_SEND_DUTY_CYCLE: int = 0x40046915  # _IOW('i', 0x15, __u32), percent 1..99

# LIRC_GET_FEATURES bits
LIRC_CAN_SEND_PULSE: int = 0x00000002
LIRC_CAN_SET_SEND_CARRIER: int = 0x00000100
LIRC_CAN_REC_MODE2: int = 0x00040000

# MODE2 word types (RX only)
LIRC_MODE2_SPACE:     int = 0x00000000
LIRC_MODE2_PULSE:     int = 0x01000000
LIRC_MODE2_FREQUENCY: int = 0x02000000
LIRC_MODE2_TIMEOUT:   int = 0x03000000
LIRC_MODE2_OVERFLOW:  int = 0x04000000
_LIRC_MODE2_MASK:     int = 0xFF000000
_LIRC_VALUE_MASK:     int = 0x00FFFFFF

LIRCBUF_SIZE: int = 1024  # max samples per TX write (kernel limit)
# Measured on a CardputerZero (kernel 6.18, gpio-ir-tx): a write whose summed
# durations exceed 500 ms fails with EINVAL (499 ms passes, 501 ms fails,
# independent of sample count). Longer codes are sent as several writes.
LIRC_MAX_WRITE_US: int = 480_000   # 500 ms limit minus a safety margin
_MIN_SPLIT_GAP_US: int = 10_000    # only cut at gaps at least this long (inter-frame)

_DEFAULT_FREQ: int = 38000
_READ_CHUNK: int = 512     # bytes per os.read call
_RX_CONTINUE_WAIT: float = 0.5  # max silence while waiting for the rest of a burst


def pattern_to_durations(pattern: bytes) -> list[int]:
    """Decode a uint16-BE mark/space pattern into a TX-ready sample list.

    The kernel needs an odd number of samples that starts and ends with a
    pulse, so a trailing space (the inter-frame gap most IR databases append)
    and any zero-length padding after the last real pulse are dropped — they
    carry no information for the receiver.

    Raises ValueError when nothing transmittable is left.
    """
    n = len(pattern) // 2
    durations = [struct.unpack_from(">H", pattern, i * 2)[0] for i in range(n)]
    while durations and (durations[-1] == 0 or len(durations) % 2 == 0):
        durations.pop()
    if not durations:
        raise ValueError("empty IR pattern")
    return durations


def split_for_kernel(durations: list[int]) -> list[tuple[list[int], int]]:
    """Split a sample list into kernel-sized writes.

    Returns ``[(segment, gap_after_us), ...]``. Every segment is odd-length,
    starts and ends with a pulse, has at most LIRCBUF_SIZE samples and
    LIRC_MAX_WRITE_US of total duration. Cuts happen only at inter-frame gaps
    (spaces >= _MIN_SPLIT_GAP_US); the cut space is returned as ``gap_after_us``
    so the caller can wait it out between writes.

    Raises ValueError when a stretch with no usable gap is itself too large.
    """
    segments: list[tuple[list[int], int]] = []
    start = 0
    total = 0
    last_gap = -1                      # index of the latest eligible cut inside the segment
    i = 0
    while i < len(durations):
        d = durations[i]
        # A long space can end the current segment even when counting it would
        # overflow: the cut gap itself is not part of the segment.
        if (i % 2 == 1 and d >= _MIN_SPLIT_GAP_US and i > start
                and total <= LIRC_MAX_WRITE_US and (i - start) <= LIRCBUF_SIZE):
            last_gap = i
        too_big = total + d > LIRC_MAX_WRITE_US or (i - start + 1) > LIRCBUF_SIZE
        if too_big:
            if last_gap < 0:
                raise ValueError(
                    "IR pattern cannot be split: no inter-frame gap within "
                    f"{LIRC_MAX_WRITE_US // 1000} ms / {LIRCBUF_SIZE} samples"
                )
            segments.append((durations[start:last_gap], durations[last_gap]))
            start = last_gap + 1
            i = max(i, start)           # the cut gap may be the current sample itself
            total = sum(durations[start:i])
            last_gap = -1
            continue                    # re-evaluate sample i against the new segment
        total += d
        i += 1
    segments.append((durations[start:], 0))
    return segments


def lirc_send(
    dev: str,
    pattern: bytes,
    freq_hz: int = _DEFAULT_FREQ,
    duty_cycle: float | None = None,
) -> None:
    """Transmit IR pulse pattern via LIRC2 device.

    pattern: alternating uint16 BE mark/space durations in microseconds,
             starting with a mark. Patterns longer than one kernel write allows
             are sent as consecutive writes, waiting out the inter-frame gap
             between them.
    duty_cycle: carrier duty as a fraction (0.33). Applied when the driver supports
             it (ENOTTY is ignored); None keeps the driver default.
    """
    segments = split_for_kernel(pattern_to_durations(pattern))
    fd = os.open(dev, os.O_WRONLY)
    try:
        # _IOW(..., __u32): the kernel get_user()s the value, so the argument
        # must be a pointer to a u32. A bare int is read as a userspace address
        # (38000 is unmapped) and fails with EFAULT (errno 14).
        fcntl.ioctl(fd, LIRC_SET_SEND_CARRIER, struct.pack("=I", freq_hz))
        if duty_cycle is not None:
            percent = min(99, max(1, round(duty_cycle * 100)))
            try:
                fcntl.ioctl(fd, LIRC_SET_SEND_DUTY_CYCLE, struct.pack("=I", percent))
            except OSError as exc:
                if exc.errno != errno.ENOTTY:   # driver without duty-cycle control
                    raise
        for segment, gap_us in segments:
            buf = array.array("I", segment).tobytes()
            written = os.write(fd, buf)
            if written != len(buf):
                raise OSError(errno.EIO, f"short write to {dev}: {written}/{len(buf)} bytes")
            if gap_us:
                time.sleep(gap_us / 1_000_000)
    finally:
        os.close(fd)


def lirc_receive(dev: str, timeout: float) -> dict | None:
    """Receive one IR burst from LIRC2 device.

    Returns {"freq": int, "data": bytes} or None on timeout.
    data: alternating uint16 BE mark/space durations in microseconds,
          starting with a mark.
    """
    fd = os.open(dev, os.O_RDONLY | os.O_NONBLOCK)
    try:
        ready, _, _ = select.select([fd], [], [], timeout)
        if not ready:
            return None

        durations: list[int] = []
        freq = 0
        done = False
        while not done:
            try:
                chunk = os.read(fd, _READ_CHUNK)
            except BlockingIOError:
                # Drained before the TIMEOUT word arrived: wait for the rest.
                more, _, _ = select.select([fd], [], [], _RX_CONTINUE_WAIT)
                if not more:
                    break
                continue
            if not chunk:
                break
            for i in range(0, len(chunk) - 3, 4):
                word = struct.unpack_from("=I", chunk, i)[0]
                kind = word & _LIRC_MODE2_MASK
                value = word & _LIRC_VALUE_MASK
                if kind == LIRC_MODE2_TIMEOUT or kind == LIRC_MODE2_OVERFLOW:
                    done = True
                    break
                if kind == LIRC_MODE2_FREQUENCY:
                    freq = value
                elif kind == LIRC_MODE2_PULSE:
                    durations.append(value)
                elif kind == LIRC_MODE2_SPACE:
                    if durations:  # a burst starts with a pulse; skip idle spaces
                        durations.append(value)

        if not durations:
            return None

        data = b"".join(struct.pack(">H", min(d, 65535)) for d in durations)
        return {"freq": freq or _DEFAULT_FREQ, "data": data}
    finally:
        os.close(fd)


def lirc_features(path: str) -> int | None:
    """LIRC_GET_FEATURES bitmask of a device, or None if it cannot be queried."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        raw = fcntl.ioctl(fd, LIRC_GET_FEATURES, b"\0\0\0\0")
        return struct.unpack("=I", raw)[0]
    except OSError:
        return None
    finally:
        os.close(fd)


def find_lirc_device(tx: bool, fallback: str) -> str:
    """Pick the /dev/lircN that can transmit (tx=True) or receive raw IR.

    lirc minor numbers follow driver probe order, so they cannot be hardcoded:
    ask each device what it can do. Returns ``fallback`` when none matches.
    """
    want = LIRC_CAN_SEND_PULSE if tx else LIRC_CAN_REC_MODE2
    for path in sorted(glob.glob("/dev/lirc[0-9]*")):
        feats = lirc_features(path)
        if feats is not None and feats & want:
            return path
    return fallback


__all__ = [
    "LIRC_GET_FEATURES", "LIRC_SET_SEND_CARRIER", "LIRC_SET_SEND_DUTY_CYCLE", "LIRC_CAN_SEND_PULSE",
    "LIRC_CAN_SET_SEND_CARRIER", "LIRC_CAN_REC_MODE2", "LIRC_MODE2_SPACE",
    "LIRC_MODE2_PULSE", "LIRC_MODE2_FREQUENCY", "LIRC_MODE2_TIMEOUT",
    "LIRC_MODE2_OVERFLOW", "LIRCBUF_SIZE", "LIRC_MAX_WRITE_US",
    "pattern_to_durations", "split_for_kernel", "lirc_send",
    "lirc_receive", "lirc_features", "find_lirc_device",
]
