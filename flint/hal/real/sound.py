"""RealSoundHAL — synthesizes a tone and plays it through the ES8389 codec.

The CardputerZero's audio path (ES8389 codec + AW8737A speaker amp) is
exposed as a standard ALSA device by the onboard device tree overlay
(cardputerzero-overlay, loaded by default — see
docs/cardputer/device-tree-overlays.md), so playback goes through the
`aplay` CLI rather than a custom I2S/ALSA binding.
"""
from __future__ import annotations

import io
import math
import os
import re
import struct
import tempfile
import threading
import wave
from typing import Callable

from flint.hal.ports import SoundPort

_SAMPLE_RATE_HZ = 22050
_AMPLITUDE = 20000  # of a signed 16-bit range (32767) — loud but not clipping

# ALSA's default start_threshold equals the buffer size, and on this card
# `aplay` negotiates a ~1s buffer by default (confirmed via `speaker-test`,
# 2026-12-01) regardless of whether an explicit --buffer-time is passed --
# an earlier version of this module requested --buffer-time=1s explicitly,
# assuming that was the cause of a quiet/truncated beep, and removing the
# flag did NOT fix it: the same ~1s threshold is just aplay's own default on
# this hardware. `aplay` will not start real playback until that many frames
# are queued, and only forces the rest out on close()/drain -- any WAV
# shorter than the negotiated buffer comes out as a quiet, rushed fragment
# dumped at the end instead of playing normally. Confirmed on real hardware,
# 2026-12-02, with a duration sweep: only a >=1s WAV plays correctly; nothing
# shorter does, with or without --buffer-time. The fix is to always pad the
# WAV out to _MIN_WAV_MS with trailing silence (see _tone_wav_bytes), so the
# buffer threshold is met while the audible tone itself stays short.
_MIN_WAV_MS = 1100

# The CardputerZero exposes two ALSA cards: the SoC's built-in HDMI audio
# (vc4hdmi, `dtparam=audio=on` fallback — nothing physically connected) and
# the ES8389 codec actually wired to the speaker/headphone amps. `aplay`
# with no -D plays to ALSA's default card, which is whichever one got
# card index 0 at boot (observed: vc4hdmi) -- silent, no error, no clue why.
# Card indices follow driver probe order and are not guaranteed stable
# across boots/kernels (same reasoning as _lirc.find_lirc_device for
# /dev/lircN), so the ES8389 card is looked up by name instead of assuming
# an index.
_CARDS_PATH = "/proc/asound/cards"
_CARD_LINE_RE = re.compile(r"^\s*(\d+)\s*\[([^]]*)\]")
_ES8389_NAME_HINT = "es8389"
_FALLBACK_DEVICE = "plughw:1,0"  # observed ES8389 card index; used only if the lookup fails


def _tone_wav_bytes(freq_hz: int, duration_ms: int) -> bytes:
    tone_frame_count = int(_SAMPLE_RATE_HZ * duration_ms / 1000)
    samples = [
        int(_AMPLITUDE * math.sin(2 * math.pi * freq_hz * i / _SAMPLE_RATE_HZ))
        for i in range(tone_frame_count)
    ]

    total_frame_count = max(tone_frame_count, int(_SAMPLE_RATE_HZ * _MIN_WAV_MS / 1000))
    samples.extend([0] * (total_frame_count - tone_frame_count))
    frames = struct.pack(f"<{total_frame_count}h", *samples)

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(_SAMPLE_RATE_HZ)
        wav.writeframes(frames)
    return buf.getvalue()


def _find_es8389_device(fallback: str) -> str:
    """Returns the `aplay -D` argument for the ES8389 card, by name lookup
    in /proc/asound/cards. Returns ``fallback`` when the card is not found
    (e.g. a board without this codec) instead of raising -- beep() then
    plays to a guessed device and may be silent, which matches every other
    sub-HAL's "pins not present" degradation instead of crashing the tool."""
    try:
        with open(_CARDS_PATH) as f:
            text = f.read()
    except OSError:
        return fallback
    for line in text.splitlines():
        match = _CARD_LINE_RE.match(line)
        if match and _ES8389_NAME_HINT in match.group(2).lower():
            return f"plughw:{match.group(1)},0"
    return fallback


class RealSoundHAL(SoundPort):
    """`exec_fn` matches `RealSysHAL.exec` (argv[] -> (returncode, output)),
    same injection pattern as RealWifiHAL/RealBtHAL/RealRfHAL."""

    def __init__(self, exec_fn: "Callable[[list[str]], tuple[int, str]]") -> None:
        self._exec = exec_fn
        self._device: "str | None" = None
        self._lock = threading.Lock()

    def _resolve_device(self) -> str:
        with self._lock:
            if self._device is None:
                self._device = _find_es8389_device(_FALLBACK_DEVICE)
            return self._device

    def beep(self, freq_hz: int = 880, duration_ms: int = 300) -> None:
        wav_bytes = _tone_wav_bytes(freq_hz, duration_ms)
        fd, path = tempfile.mkstemp(suffix=".wav")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(wav_bytes)
            self._exec(["aplay", "-q", "-D", self._resolve_device(), path])
        finally:
            os.unlink(path)
